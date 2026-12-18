
import logging

from fastapi import HTTPException, UploadFile, status
import pymupdf
from sqlalchemy import select

from app.db import AsyncSessionLocal
from app.models import Book, Chapter
from app.schemas import BookOut, GetBooksRequest, GlobalResponse, IngestBookRequest
from app.services.pdf_parser import parse_pdf_with_ai, validate_pdf

logger = logging.getLogger(__name__)


async def ingest_book(file: UploadFile, meta: IngestBookRequest) -> GlobalResponse[list[tuple[str, int]]]:
    file_stream = await file.read()
    validate_pdf(file_stream, None)

    try:
        doc = pymupdf.open(stream=file_stream, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Invalid PDF file: {exc}") from exc

    try:
        validate_pdf(file_stream, doc)
        logger.info("Starting AI PDF parsing (%d pages)", len(doc))
        toc, book_map = await parse_pdf_with_ai(file_stream, doc)
        logger.info("AI PDF parsing finished (%d chapters)", len(book_map))
    finally:
        if hasattr(doc, "close"):
            doc.close()

    async with AsyncSessionLocal() as s, s.begin():
        book = Book(name=meta.name, grade=meta.grade, subject=meta.subject)
        s.add(book)

        for title, content in book_map:
            clean_title = title.replace("\x00", "").strip()[:200]
            chp = Chapter(
                book=book,
                name=clean_title,
                content=content.replace("\x00", ""),
            )
            s.add(chp)

    return GlobalResponse(data=toc)

async def get_books(params: GetBooksRequest) -> GlobalResponse[list[BookOut]]:
    
    async with AsyncSessionLocal() as s:
        stmt = select(Book).where(Book.is_active.is_(True))
        
        if params.subject is not None:
            stmt = stmt.where(Book.subject == params.subject)
        
        if params.grade is not None:
            stmt = stmt.where(Book.grade == params.grade)
            
        offset = max(params.page - 1, 0) * params.size
        stmt = stmt.order_by(Book.updated_at.desc()).limit(params.size).offset(offset)

        books = (await s.scalars(stmt)).all()
        return GlobalResponse(data=books)