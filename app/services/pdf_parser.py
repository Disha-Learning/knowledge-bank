
import html
import logging
import re
from typing import Any

from fastapi import HTTPException, status
from pymupdf import pymupdf

PDF_MAGIC = b"%PDF"
MIN_TOC_CHP_COUNT = 4
TITLE_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)

logger = logging.getLogger(__name__)

def validate_pdf(file, doc: pymupdf.Document):
    
    if not file.startswith(PDF_MAGIC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Not a valid PDF")

    # if doc.needs_pass:
    #     raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Password protected PDF")
    
    # sample_text = "".join(doc[i].get_text() for i in range(min(10, len(doc))))
    
    # if len(sample_text.strip()) < 200:
    #     raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Scanned PDF, unable to get text layer")
        
    
def get_chapter_list(pages: list[dict[str, Any]]) -> list[tuple[str, int]]:
    
    found = []
    
    for i, page in enumerate(pages):
        m = TITLE_RE.search(page["text"])
        
        if not m:
            continue
        
        title = m.group(1).replace("**", "").strip()
        logger.info("Found chapter: %s at page %d", title, i)
        found.append((title, i))
    
    if found:
        return found
            
    
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unable to get chapters")

NOISE_CHARS_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff\ufffd"
    r"\u2022\u2023\u2043\u2219"
    r"\u2500-\u27bf"
    r"\ue000-\uf8ff"
    r"\U000F0000-\U0010FFFF]"
)


def strip_html_and_markdown(text: str) -> str:
    """Remove HTML, Markdown, newlines, and noisy PDF symbols from extracted text."""
    # Rejoin words broken across PDF lines by a trailing hyphen before flattening whitespace.
    cleaned = re.sub(r"([A-Za-z])-\s*\n+\s*([a-z])", r"\1\2", text)

    cleaned = re.sub(r"<!--.*?-->", " ", cleaned, flags=re.DOTALL)
    cleaned = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", cleaned, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<br\s*/?>", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"</(p|div|li|tr|h[1-6])>", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", "", cleaned)
    cleaned = html.unescape(cleaned)

    cleaned = re.sub(r"^[ \t]*(?:```|~~~)[^\n]*$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"^[ \t]{0,3}#{1,6}[ \t]+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^[ \t]{0,3}>[ \t]?", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^[ \t]*([-*_])(?:\s*\1){2,}[ \t]*$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^[ \t]*\|?[\s:-]+\|[\s|:-]*$", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\|", " ", cleaned)
    cleaned = re.sub(r"^[ \t]*[-*+][ \t]+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"`([^`\n]+)`", r"\1", cleaned)
    cleaned = re.sub(r"~~(.+?)~~", r"\1", cleaned)
    cleaned = re.sub(r"\*\*(.+?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"__(.+?)__", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"(?<!\w)_([^_\n]+)_(?!\w)", r"\1", cleaned)
    cleaned = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|>~])", r"\1", cleaned)

    cleaned = NOISE_CHARS_RE.sub("", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def get_chapter_content(pages: list[dict[str, Any]], toc: list[tuple[str, int]]) -> list[tuple[str, str]]:
    
    chp_map = []
    for i, (title, start) in enumerate(toc):
        end = toc[i+1][1] if i+1 < len(toc) else len(pages)
        
        raw_text = "\n".join(pages[p]["text"] for p in range(start, end)).strip()
        chp_map.append((title, strip_html_and_markdown(raw_text)))
    
    return chp_map
    
    