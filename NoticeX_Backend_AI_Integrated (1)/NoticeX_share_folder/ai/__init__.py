"""
NoticeX AI Intelligence Engine
Handles:
- OCR & PDF circular text extraction
- Structured notice parsing (task, deadline, location, requirements, priority)
- Semantic matching & duplicate notice detection
- Cross-source deadline-change detection & conflict identification
"""

from .ocr_engine import extract_text_from_pdf, extract_text_from_image, process_document
from .extractor import NoticeExtractor
from .matcher import NoticeMatcher

__all__ = [
    "extract_text_from_pdf",
    "extract_text_from_image",
    "process_document",
    "NoticeExtractor",
    "NoticeMatcher",
]
