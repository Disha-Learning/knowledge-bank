import unittest

import fitz
import pymupdf4llm
from fastapi import HTTPException

from app.services.pdf_parser import (
    get_chapter_content,
    get_chapter_list,
    strip_html_and_markdown,
    validate_pdf,
)


def _make_sample_pdf_bytes(pages_lines: list[list[str]]) -> bytes:
    """Build a minimal real PDF in memory using PyMuPDF."""
    doc = fitz.open()
    try:
        for lines in pages_lines:
            page = doc.new_page()
            y = 72
            for line in lines:
                page.insert_text((72, y), line, fontsize=12)
                y += 18
        return doc.tobytes()
    finally:
        doc.close()


class ValidatePdfTests(unittest.TestCase):
    def test_accepts_real_pdf_bytes(self):
        pdf_bytes = _make_sample_pdf_bytes([["Hello PDF"]])
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            validate_pdf(pdf_bytes, doc)
        finally:
            doc.close()

    def test_rejects_non_pdf_header(self):
        with self.assertRaises(HTTPException) as ctx:
            validate_pdf(b"NOT_A_PDF_FILE", None)  # type: ignore[arg-type]
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertIn("Not a valid PDF", ctx.exception.detail)

    def test_rejects_empty_bytes(self):
        with self.assertRaises(HTTPException) as ctx:
            validate_pdf(b"", None)  # type: ignore[arg-type]
        self.assertEqual(ctx.exception.status_code, 400)


class GetChapterListTests(unittest.TestCase):
    def test_extracts_chapters_and_strips_bold_markdown(self):
        pages = [
            {"text": "Preface without heading"},
            {"text": "# **Chapter 1: Matter**\nMatter has mass."},
            {"text": "## Subtopic\nMore details on matter."},
            {"text": "# Chapter 2: Atoms\nAtoms combine."},
        ]
        chapters = get_chapter_list(pages)
        self.assertEqual(
            chapters,
            [("Chapter 1: Matter", 1), ("Chapter 2: Atoms", 3)],
        )

    def test_raises_422_when_no_h1_headings_found(self):
        pages = [
            {"text": "## Only a second-level heading"},
            {"text": "Plain paragraph text"},
        ]
        with self.assertRaises(HTTPException) as ctx:
            get_chapter_list(pages)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertIn("Unable to get chapters", ctx.exception.detail)

    def test_real_pdf_roundtrip_with_pymupdf4llm(self):
        pdf_bytes = _make_sample_pdf_bytes(
            [
                ["# Chapter 1 Light", "Light travels in straight lines."],
                ["# Chapter 2 Sound", "Sound is produced by vibration."],
            ]
        )
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            validate_pdf(pdf_bytes, doc)
            pages = pymupdf4llm.to_markdown(doc, page_chunks=True)
        finally:
            doc.close()
        self.assertEqual(len(pages), 2)
        combined = " ".join(p["text"] for p in pages)
        self.assertIn("Light travels", combined)
        self.assertIn("Sound is produced", combined)


class StripHtmlAndMarkdownTests(unittest.TestCase):
    def test_rejoins_hyphenated_words_across_line_breaks(self):
        raw = "Plants perform photo-\n  synthesis in leaves."
        self.assertEqual(
            strip_html_and_markdown(raw),
            "Plants perform photosynthesis in leaves.",
        )

    def test_strips_html_tags_comments_scripts_and_unescapes_entities(self):
        raw = (
            "<!-- comment --><style>.x{color:red}</style>"
            "<script>alert(1)</script><p>A &amp; B &lt; C</p><br/><div>Done</div>"
        )
        self.assertEqual(strip_html_and_markdown(raw), "A & B < C Done")

    def test_strips_markdown_syntax_links_images_and_tables(self):
        raw = (
            "```python\nx = 1\n```\n"
            "# Title\n"
            "> Quote\n"
            "![Diagram](img.png) and [Read more](https://example.com)\n"
            "| Col1 | Col2 |\n"
            "| --- | --- |\n"
            "- **Bold** *item* `code` ~~old~~\n"
            "---"
        )
        cleaned = strip_html_and_markdown(raw)
        self.assertIn("Title", cleaned)
        self.assertIn("Quote", cleaned)
        self.assertIn("Diagram and Read more", cleaned)
        self.assertIn("Bold item code old", cleaned)
        self.assertNotIn("```", cleaned)
        self.assertNotIn("https://example.com", cleaned)
        self.assertNotIn("|", cleaned)

    def test_removes_nul_control_bom_and_pua_glyphs(self):
        raw = "56\x00\x00C\ufeff\ufffd\ue001\u2022 text"
        self.assertEqual(strip_html_and_markdown(raw), "56C text")


class GetChapterContentTests(unittest.TestCase):
    def test_slices_pages_between_chapter_boundaries(self):
        pages = [
            {"text": "Cover"},
            {"text": "# Ch 1\nPage 1 text."},
            {"text": "Page 2 text."},
            {"text": "# Ch 2\nPage 3 text."},
        ]
        toc = [("Ch 1", 1), ("Ch 2", 3)]
        result = get_chapter_content(pages, toc)
        self.assertEqual(
            result,
            [
                ("Ch 1", "Ch 1 Page 1 text. Page 2 text."),
                ("Ch 2", "Ch 2 Page 3 text."),
            ],
        )


if __name__ == "__main__":
    unittest.main()
