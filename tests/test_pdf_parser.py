from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from google.genai import types
import pymupdf

from app.schemas import BookTocExtraction, ExtractedChapterChunk, ExtractedFigure, TocChapter
from app.services.pdf_parser import (
    crop_figure_png,
    extract_toc_with_ai,
    normalize_toc_chapters,
    parse_pdf_with_ai,
    slice_pdf_pages,
    validate_pdf,
)


def _make_sample_pdf_bytes(page_count: int, *, draw_rect: bool = False) -> bytes:
    """Build a minimal real PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    try:
        for i in range(page_count):
            page = doc.new_page()
            page.insert_text((72, 72), f"Page {i + 1}", fontsize=12)
            if draw_rect:
                page.draw_rect(pymupdf.Rect(100, 120, 300, 260), color=(0, 0, 1), fill=(0.8, 0.9, 1))
        return doc.tobytes()
    finally:
        doc.close()


def _make_fake_genai_client(responses: list[object]):
    """Create a mock google.genai Client returning sequential responses from generate_content."""
    uploaded_counter = {"n": 0}
    uploaded_page_counts: list[int] = []
    deleted_names: list[str] = []

    async def fake_upload(*, file, config=None):
        uploaded_counter["n"] += 1
        raw = file.read()
        with pymupdf.open(stream=raw, filetype="pdf") as sub:
            uploaded_page_counts.append(len(sub))
        return SimpleNamespace(
            name=f"files/pdf-{uploaded_counter['n']}",
            state=types.FileState.ACTIVE,
        )

    async def fake_delete(*, name, config=None):
        deleted_names.append(name)
        return SimpleNamespace()

    response_iter = iter(responses)

    async def fake_generate_content(*, model, contents, config):
        return SimpleNamespace(parsed=next(response_iter), text=None)

    async def fake_count_tokens(*, model, contents, config=None):
        return SimpleNamespace(total_tokens=1234)

    client = SimpleNamespace(
        aio=SimpleNamespace(
            files=SimpleNamespace(
                upload=AsyncMock(side_effect=fake_upload),
                get=AsyncMock(),
                delete=AsyncMock(side_effect=fake_delete),
            ),
            models=SimpleNamespace(
                count_tokens=AsyncMock(side_effect=fake_count_tokens),
                generate_content=AsyncMock(side_effect=fake_generate_content),
            ),
        ),
        uploaded_page_counts=uploaded_page_counts,
        deleted_names=deleted_names,
    )
    return client


class ValidatePdfTests(unittest.TestCase):
    def test_accepts_real_pdf_bytes(self):
        pdf_bytes = _make_sample_pdf_bytes(1)
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        try:
            validate_pdf(pdf_bytes, doc)
        finally:
            doc.close()

    def test_rejects_non_pdf_header(self):
        with self.assertRaises(HTTPException) as ctx:
            validate_pdf(b"NOT_A_PDF_FILE", None)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Not a valid PDF", ctx.exception.detail)

    def test_rejects_empty_bytes(self):
        with self.assertRaises(HTTPException) as ctx:
            validate_pdf(b"", None)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_rejects_password_protected_pdf(self):
        fake_doc = MagicMock(needs_pass=True)
        with self.assertRaises(HTTPException) as ctx:
            validate_pdf(b"%PDF-1.4", fake_doc)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertIn("Password protected", ctx.exception.detail)


class SliceAndNormalizeTests(unittest.TestCase):
    def test_slice_pdf_pages_returns_1_based_inclusive_range(self):
        pdf_bytes = _make_sample_pdf_bytes(5)
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            sliced = slice_pdf_pages(doc, 2, 4)
        with pymupdf.open(stream=sliced, filetype="pdf") as sub:
            self.assertEqual(len(sub), 3)
            self.assertIn("Page 2", sub[0].get_text())
            self.assertIn("Page 4", sub[2].get_text())

    def test_normalize_toc_chapters_sorts_clamps_and_fixes_end_pages(self):
        raw = [
            TocChapter(title="  Chapter 2: Atoms  ", start_page=12, end_page=0),
            TocChapter(title=" ", start_page=1, end_page=2),
            TocChapter(title="Chapter 1: Matter", start_page=0, end_page=999),
        ]
        normalized = normalize_toc_chapters(raw, total_pages=25)
        self.assertEqual(
            normalized,
            [
                TocChapter(title="Chapter 1: Matter", start_page=1, end_page=25),
                TocChapter(title="Chapter 2: Atoms", start_page=12, end_page=25),
            ],
        )

    def test_normalize_toc_chapters_raises_422_when_empty(self):
        with self.assertRaises(HTTPException) as ctx:
            normalize_toc_chapters([], total_pages=10)
        self.assertEqual(ctx.exception.status_code, 422)


class CropFigureTests(unittest.TestCase):
    def test_crops_normalized_bbox_to_png_bytes(self):
        pdf_bytes = _make_sample_pdf_bytes(1, draw_rect=True)
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            png = crop_figure_png(doc[0], [100, 150, 400, 600])
        self.assertIsNotNone(png)
        assert png is not None
        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_returns_none_for_invalid_or_tiny_bbox(self):
        pdf_bytes = _make_sample_pdf_bytes(1)
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            self.assertIsNone(crop_figure_png(doc[0], [100, 100, 102, 200]))
            self.assertIsNone(crop_figure_png(doc[0], [100, 100]))


class TwoPassAiParsingTests(unittest.IsolatedAsyncioTestCase):
    async def test_toc_found_in_first_20_pages_skips_full_pdf_pass(self):
        pdf_bytes = _make_sample_pdf_bytes(30)
        client = _make_fake_genai_client(
            [
                BookTocExtraction(
                    toc_found=True,
                    chapters=[
                        TocChapter(title="Ch 1", start_page=3, end_page=15),
                        TocChapter(title="Ch 2", start_page=16, end_page=30),
                    ],
                )
            ]
        )

        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            chapters = await extract_toc_with_ai(doc, pdf_bytes, client=client)

        self.assertEqual(len(chapters), 2)
        self.assertEqual(client.uploaded_page_counts, [20])
        self.assertEqual(client.deleted_names, ["files/pdf-1"])

    async def test_toc_missing_in_first_20_pages_falls_back_to_full_pdf(self):
        pdf_bytes = _make_sample_pdf_bytes(28)
        client = _make_fake_genai_client(
            [
                BookTocExtraction(toc_found=False, chapters=[]),
                BookTocExtraction(
                    toc_found=True,
                    chapters=[TocChapter(title="Full Ch 1", start_page=1, end_page=28)],
                ),
            ]
        )

        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            chapters = await extract_toc_with_ai(doc, pdf_bytes, client=client)

        self.assertEqual(chapters, [TocChapter(title="Full Ch 1", start_page=1, end_page=28)])
        self.assertEqual(client.uploaded_page_counts, [20, 28])
        self.assertEqual(client.deleted_names, ["files/pdf-1", "files/pdf-2"])

    async def test_toc_missing_on_short_pdf_raises_422_without_second_upload(self):
        pdf_bytes = _make_sample_pdf_bytes(6)
        client = _make_fake_genai_client([BookTocExtraction(toc_found=False, chapters=[])])

        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            with self.assertRaises(HTTPException) as ctx:
                await extract_toc_with_ai(doc, pdf_bytes, client=client)

        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(client.uploaded_page_counts, [6])
        self.assertEqual(client.deleted_names, ["files/pdf-1"])

    async def test_parse_pdf_with_ai_batches_chapters_crops_figures_and_uploads_to_s3(self):
        pdf_bytes = _make_sample_pdf_bytes(13, draw_rect=True)
        # Ch 1 spans pages 2..13 (12 pages -> 2 batches: 10 pages + 2 pages).
        client = _make_fake_genai_client(
            [
                BookTocExtraction(
                    toc_found=True,
                    chapters=[TocChapter(title="Chapter 1: Optics", start_page=2, end_page=13)],
                ),
                ExtractedChapterChunk(
                    content="Snell's law: $n_1 \\sin \\theta_1 = n_2 \\sin \\theta_2$\n\n[[FIGURE:fig_1]]",
                    figures=[
                        ExtractedFigure(
                            id="fig_1",
                            page_number=1,
                            caption="Figure 1.1: Refraction",
                            description="Light ray bending at boundary.",
                            bbox_2d=[150, 150, 350, 550],
                        )
                    ],
                ),
                ExtractedChapterChunk(
                    content="Total internal reflection summary.",
                    figures=[],
                ),
            ]
        )

        uploaded_pngs: list[bytes] = []

        def fake_s3_upload(image_bytes: bytes, path: str = "chapters/images") -> str:
            uploaded_pngs.append(image_bytes)
            return f"https://s3.example.com/{path}/fig_{len(uploaded_pngs)}.png"

        with (
            pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc,
            patch("app.services.pdf_parser.s3_service.upload_image_and_get_url", side_effect=fake_s3_upload),
            self.assertLogs("app.services.pdf_parser", level="INFO") as logs,
        ):
            toc, book_map = await parse_pdf_with_ai(pdf_bytes, doc, client=client)

        self.assertEqual(client.aio.models.count_tokens.await_count, 3)
        self.assertTrue(any("Gemini count_tokens for toc-preview.pdf: 1234 input tokens" in msg for msg in logs.output))
        self.assertTrue(any("Gemini count_tokens for chapter-p2-11.pdf: 1234 input tokens" in msg for msg in logs.output))

        self.assertEqual(toc, [("Chapter 1: Optics", 1)])
        self.assertEqual(len(book_map), 1)
        title, content = book_map[0]
        self.assertEqual(title, "Chapter 1: Optics")
        self.assertIn("$n_1 \\sin \\theta_1 = n_2 \\sin \\theta_2$", content)
        self.assertIn("![Figure 1.1: Refraction](https://s3.example.com/chapters/images/fig_1.png)", content)
        self.assertIn("*Light ray bending at boundary.*", content)
        self.assertIn("Total internal reflection summary.", content)
        self.assertEqual(len(uploaded_pngs), 1)
        self.assertTrue(uploaded_pngs[0].startswith(b"\x89PNG"))
        self.assertEqual(client.uploaded_page_counts, [13, 10, 2])
        self.assertEqual(len(client.deleted_names), 3)


if __name__ == "__main__":
    unittest.main()
