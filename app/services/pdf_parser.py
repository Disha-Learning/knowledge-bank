import asyncio
from contextlib import asynccontextmanager
import io
import logging
from typing import TypeVar

from fastapi import HTTPException, status
from google import genai
from google.genai import types
import pymupdf
from pydantic import BaseModel

from app.config import settings
from app.prompts.loader import load_prompt
from app.schemas import BookTocExtraction, ExtractedChapterChunk, ExtractedFigure, TocChapter
from app.services import s3_service

PDF_MAGIC = b"%PDF"
TOC_PREVIEW_PAGES = 20
MAX_CHAPTER_BATCH_PAGES = 10
CHAPTER_CONCURRENCY = 4
MAX_FILE_POLL_ATTEMPTS = 60
FILE_POLL_INTERVAL_SECONDS = 1.0
FIGURE_DPI = 200

SchemaT = TypeVar("SchemaT", bound=BaseModel)
logger = logging.getLogger(__name__)


def get_genai_client() -> genai.Client:
    """Create a Google GenAI client using configured credentials."""
    return genai.Client(api_key=settings.GEMINI_API_KEY)


def validate_pdf(file_bytes: bytes, doc: pymupdf.Document | None) -> None:
    """Validate PDF magic header, encryption state, and non-empty page count."""
    if not file_bytes.startswith(PDF_MAGIC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a valid PDF")

    if doc is not None:
        if doc.needs_pass:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Password protected PDF")
        if len(doc) == 0:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "PDF has no pages")


def slice_pdf_pages(doc: pymupdf.Document, start_page: int, end_page: int) -> bytes:
    """Return PDF bytes for 1-based inclusive page range [start_page, end_page]."""
    sub_doc = pymupdf.open()
    try:
        sub_doc.insert_pdf(doc, from_page=start_page - 1, to_page=end_page - 1)
        return sub_doc.tobytes()
    finally:
        sub_doc.close()


def _parse_structured_response(response: object, schema_cls: type[SchemaT]) -> SchemaT:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, schema_cls):
        return parsed
    if isinstance(parsed, dict):
        return schema_cls.model_validate(parsed)

    raw_text = getattr(response, "text", None)
    if raw_text:
        try:
            return schema_cls.model_validate_json(raw_text)
        except Exception as exc:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                f"AI returned invalid structured response for {schema_cls.__name__}: {exc}",
            ) from exc

    raise HTTPException(
        status.HTTP_502_BAD_GATEWAY,
        f"AI did not return a structured response for {schema_cls.__name__}.",
    )


@asynccontextmanager
async def _uploaded_pdf(client: genai.Client, pdf_bytes: bytes, display_name: str):
    """Upload PDF bytes to Gemini Files API, wait until active, and always clean up."""
    uploaded = await client.aio.files.upload(
        file=io.BytesIO(pdf_bytes),
        config=types.UploadFileConfig(
            mime_type="application/pdf",
            display_name=display_name,
        ),
    )
    try:
        attempts = 0
        while uploaded.state == types.FileState.PROCESSING:
            attempts += 1
            if attempts > MAX_FILE_POLL_ATTEMPTS:
                raise HTTPException(
                    status.HTTP_504_GATEWAY_TIMEOUT,
                    f"Timed out waiting for Gemini to process {display_name}",
                )
            await asyncio.sleep(FILE_POLL_INTERVAL_SECONDS)
            uploaded = await client.aio.files.get(name=uploaded.name)

        if uploaded.state == types.FileState.FAILED:
            raise HTTPException(
                status.HTTP_502_BAD_GATEWAY,
                f"Gemini failed to process PDF file {display_name}",
            )
        yield uploaded
    finally:
        file_name = getattr(uploaded, "name", None)
        if file_name:
            try:
                await client.aio.files.delete(name=file_name)
            except Exception:
                logger.warning("Failed to delete Gemini uploaded file %s", file_name, exc_info=True)


async def _log_pdf_input_tokens(
    client: genai.Client,
    *,
    uploaded_file: types.File,
    display_name: str,
    system_prompt: str,
    user_prompt: str,
) -> int | None:
    """Count and log input tokens for an uploaded PDF request via Gemini count_tokens API."""
    try:
        token_count = await client.aio.models.count_tokens(
            model=settings.GEMINI_MODEL,
            contents=[uploaded_file, user_prompt],
            config=types.CountTokensConfig(system_instruction=system_prompt),
        )
        total_tokens = getattr(token_count, "total_tokens", None)
        logger.info("Gemini count_tokens for %s: %s input tokens", display_name, total_tokens)
        return total_tokens
    except Exception:
        logger.warning("Gemini count_tokens failed for %s", display_name, exc_info=True)
        return None


async def _generate_structured_for_pdf(
    client: genai.Client,
    *,
    pdf_bytes: bytes,
    display_name: str,
    system_prompt: str,
    user_prompt: str,
    schema_cls: type[SchemaT],
) -> SchemaT:
    try:
        async with _uploaded_pdf(client, pdf_bytes, display_name) as uploaded:
            await _log_pdf_input_tokens(
                client,
                uploaded_file=uploaded,
                display_name=display_name,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
            )
            response = await client.aio.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=[uploaded, user_prompt],
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    response_mime_type="application/json",
                    response_schema=schema_cls,
                    temperature=0.1,
                ),
            )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Gemini PDF parsing failed for %s", display_name)
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"AI PDF parsing failed: {exc}",
        ) from exc

    return _parse_structured_response(response, schema_cls)


def normalize_toc_chapters(raw_chapters: list[TocChapter], total_pages: int) -> list[TocChapter]:
    """Clean chapter titles, sort by start_page, and clamp 1-based page ranges to [1, total_pages]."""
    cleaned: list[tuple[int, int, TocChapter]] = []
    for idx, ch in enumerate(raw_chapters):
        title = " ".join(ch.title.split()).strip()
        if not title:
            continue
        start = max(1, min(ch.start_page, total_pages))
        cleaned.append((start, idx, TocChapter(title=title, start_page=start, end_page=ch.end_page)))

    if not cleaned:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unable to detect chapters from PDF")

    cleaned.sort(key=lambda item: (item[0], item[1]))
    ordered = [item[2] for item in cleaned]

    normalized: list[TocChapter] = []
    for i, ch in enumerate(ordered):
        next_start = ordered[i + 1].start_page if i + 1 < len(ordered) else total_pages + 1
        end = ch.end_page
        if end < ch.start_page:
            end = max(ch.start_page, next_start - 1) if i + 1 < len(ordered) else total_pages
        end = max(ch.start_page, min(end, total_pages))
        normalized.append(TocChapter(title=ch.title, start_page=ch.start_page, end_page=end))

    return normalized


async def extract_toc_with_ai(
    doc: pymupdf.Document,
    full_pdf_bytes: bytes,
    *,
    client: genai.Client,
) -> list[TocChapter]:
    """Extract chapter boundaries using a 2-pass strategy: first 20 pages, then full PDF fallback."""
    total_pages = len(doc)
    preview_end = min(total_pages, TOC_PREVIEW_PAGES)
    preview_bytes = slice_pdf_pages(doc, 1, preview_end)
    toc_prompt = load_prompt("pdf_toc")

    logger.info("Running TOC pass 1 on pages 1-%d (total pages: %d)", preview_end, total_pages)
    first_pass = await _generate_structured_for_pdf(
        client,
        pdf_bytes=preview_bytes,
        display_name="toc-preview.pdf",
        system_prompt=toc_prompt,
        user_prompt=(
            f"The full textbook PDF has {total_pages} pages total. "
            f"This attached preview contains PDF pages 1 to {preview_end}. "
            "Check if the Table of Contents (or complete chapter listing) is present here. "
            "If found, set toc_found=true and return all chapters with 1-based PDF page ranges."
        ),
        schema_cls=BookTocExtraction,
    )

    if first_pass.toc_found and first_pass.chapters:
        return normalize_toc_chapters(first_pass.chapters, total_pages)

    if total_pages <= TOC_PREVIEW_PAGES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unable to detect chapters from PDF")

    logger.info("TOC not found in first %d pages; running pass 2 on full PDF (%d pages)", preview_end, total_pages)
    second_pass = await _generate_structured_for_pdf(
        client,
        pdf_bytes=full_pdf_bytes,
        display_name="full-book-toc.pdf",
        system_prompt=toc_prompt,
        user_prompt=(
            f"The attached full textbook PDF has {total_pages} pages total. "
            "Identify every chapter in the textbook and return each chapter's title and 1-based PDF page range."
        ),
        schema_cls=BookTocExtraction,
    )

    if not second_pass.chapters:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unable to detect chapters from PDF")

    return normalize_toc_chapters(second_pass.chapters, total_pages)


def crop_figure_png(page: pymupdf.Page, bbox_2d: list[int], dpi: int = FIGURE_DPI) -> bytes | None:
    """Crop a normalized [ymin, xmin, ymax, xmax] (0..1000) region from a PDF page into PNG bytes."""
    if len(bbox_2d) != 4:
        return None

    ymin, xmin, ymax, xmax = bbox_2d
    ymin = max(0, min(1000, ymin))
    xmin = max(0, min(1000, xmin))
    ymax = max(0, min(1000, ymax))
    xmax = max(0, min(1000, xmax))

    if xmax - xmin < 5 or ymax - ymin < 5:
        return None

    rect = page.rect
    clip = pymupdf.Rect(
        rect.x0 + (xmin / 1000.0) * rect.width,
        rect.y0 + (ymin / 1000.0) * rect.height,
        rect.x0 + (xmax / 1000.0) * rect.width,
        rect.y0 + (ymax / 1000.0) * rect.height,
    )
    pix = page.get_pixmap(clip=clip, dpi=dpi)
    return pix.tobytes("png")


def _format_figure_markdown(fig: ExtractedFigure, image_url: str | None) -> str:
    caption = " ".join(fig.caption.replace("[", "(").replace("]", ")").split()).strip() or "Figure"
    description = " ".join(fig.description.split()).strip()

    if image_url:
        if description and description.lower() != caption.lower():
            return f"![{caption}]({image_url})\n*{description}*"
        return f"![{caption}]({image_url})"

    if description:
        return f"[Figure: {caption} — {description}]"
    return f"[Figure: {caption}]"


async def _extract_chapter_chunk(
    doc: pymupdf.Document,
    *,
    client: genai.Client,
    chapter_title: str,
    batch_start: int,
    batch_end: int,
    chapter_prompt: str,
) -> str:
    batch_bytes = slice_pdf_pages(doc, batch_start, batch_end)
    batch_page_count = batch_end - batch_start + 1

    extracted = await _generate_structured_for_pdf(
        client,
        pdf_bytes=batch_bytes,
        display_name=f"chapter-p{batch_start}-{batch_end}.pdf",
        system_prompt=chapter_prompt,
        user_prompt=(
            f"Extract the content for chapter '{chapter_title}' from this {batch_page_count}-page PDF chunk "
            f"(corresponding to original PDF pages {batch_start} to {batch_end}). "
            f"For figures, set page_number between 1 and {batch_page_count} relative to this attached chunk."
        ),
        schema_cls=ExtractedChapterChunk,
    )

    content = extracted.content.strip()
    trailing_figures: list[str] = []

    for fig in extracted.figures:
        image_url: str | None = None
        if 1 <= fig.page_number <= batch_page_count:
            pdf_page_idx = (batch_start - 1) + (fig.page_number - 1)
            png_bytes = crop_figure_png(doc[pdf_page_idx], fig.bbox_2d)
            if png_bytes:
                image_url = await asyncio.to_thread(s3_service.upload_image_and_get_url, png_bytes)

        figure_md = _format_figure_markdown(fig, image_url)
        placeholder = f"[[FIGURE:{fig.id}]]"
        if placeholder in content:
            content = content.replace(placeholder, figure_md)
        else:
            trailing_figures.append(figure_md)

    if trailing_figures:
        joined_figures = "\n\n".join(trailing_figures)
        content = f"{content}\n\n{joined_figures}".strip() if content else joined_figures

    return content


async def _extract_single_chapter(
    doc: pymupdf.Document,
    *,
    client: genai.Client,
    chapter: TocChapter,
    chapter_prompt: str,
    semaphore: asyncio.Semaphore,
) -> str:
    async with semaphore:
        chunk_texts: list[str] = []
        for batch_start in range(chapter.start_page, chapter.end_page + 1, MAX_CHAPTER_BATCH_PAGES):
            batch_end = min(batch_start + MAX_CHAPTER_BATCH_PAGES - 1, chapter.end_page)
            chunk_text = await _extract_chapter_chunk(
                doc,
                client=client,
                chapter_title=chapter.title,
                batch_start=batch_start,
                batch_end=batch_end,
                chapter_prompt=chapter_prompt,
            )
            if chunk_text:
                chunk_texts.append(chunk_text)
        return "\n\n".join(chunk_texts).strip()


async def parse_pdf_with_ai(
    file_bytes: bytes,
    doc: pymupdf.Document,
    *,
    client: genai.Client | None = None,
) -> tuple[list[tuple[str, int]], list[tuple[str, str]]]:
    """Run two-pass TOC detection and AI extraction (Markdown + LaTeX + cropped S3 figures)."""
    active_client = client or get_genai_client()
    chapters = await extract_toc_with_ai(doc, file_bytes, client=active_client)

    chapter_prompt = load_prompt("pdf_chapter")
    semaphore = asyncio.Semaphore(CHAPTER_CONCURRENCY)

    contents = await asyncio.gather(
        *(
            _extract_single_chapter(
                doc,
                client=active_client,
                chapter=ch,
                chapter_prompt=chapter_prompt,
                semaphore=semaphore,
            )
            for ch in chapters
        )
    )

    toc = [(ch.title, ch.start_page - 1) for ch in chapters]
    book_map = [(ch.title, content) for ch, content in zip(chapters, contents, strict=True)]
    return toc, book_map
