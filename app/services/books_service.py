
import logging

import fitz
import pymupdf4llm
from fastapi import UploadFile
from sqlalchemy import select

from app.db import AsyncSessionLocal
from app.models import Book, Chapter
from app.schemas import BookOut, GetBooksRequest, GlobalResponse, IngestBookRequest
from app.services.pdf_parser import get_chapter_content, get_chapter_list, validate_pdf

logger = logging.getLogger(__name__)


async def ingest_book(file: UploadFile, meta: IngestBookRequest) -> GlobalResponse[list[tuple[str, int]]]:
    
    file_stream = file.file.read()
    doc = fitz.open(stream=file_stream, filetype="pdf")
    validate_pdf(file_stream, doc)
    logger.info("Starting markdown conversion")
    markdown = pymupdf4llm.to_markdown(doc, page_chunks=True)
    logger.info("Markdown conversion finished!")
    toc = get_chapter_list(markdown)
    book_map = get_chapter_content(markdown, toc)
    
    async with AsyncSessionLocal() as s, s.begin():
        book = Book(name= meta.name, grade= meta.grade, subject= meta.subject)
        s.add(book)
        
        for (title, content) in book_map:
            chp = Chapter(
                book=book,
                name=title.replace("\x00", ""),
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