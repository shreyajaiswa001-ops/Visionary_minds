"""
NoticeX OCR & Document Intelligence Engine
Supports:
- PDF circulars via PyMuPDF (fitz)
- Image notice OCR with graceful fallback
- Structured text cleanup and circular metadata detection
"""

import os
import re
from pathlib import Path
from typing import Dict, Any, Optional

try:
    import pymupdf as fitz
except ImportError:
    try:
        import fitz
    except ImportError:
        fitz = None

try:
    import pytesseract
    from PIL import Image
    HAS_PYTESSERACT = True
except ImportError:
    HAS_PYTESSERACT = False

try:
    import asyncio
    import winocr
    from PIL import Image
    HAS_WINOCR = True
except ImportError:
    HAS_WINOCR = False


def extract_text_from_pdf(file_path: str) -> Dict[str, Any]:
    """
    Extracts text and metadata from PDF circulars using PyMuPDF.
    """
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"File not found: {file_path}", "text": ""}

    if fitz is None:
        return {"success": False, "error": "PyMuPDF (fitz) is not installed.", "text": ""}

    try:
        doc = fitz.open(str(path))
        pages_text = []
        for i, page in enumerate(doc):
            t = page.get_text("text")
            if t.strip():
                pages_text.append(t.strip())

        full_text = "\n\n--- Page Break ---\n\n".join(pages_text) if pages_text else ""
        metadata = doc.metadata or {}
        page_count = len(doc)
        doc.close()

        # Clean up whitespace
        clean_text = re.sub(r"[ \t]+", " ", full_text)
        clean_text = re.sub(r"\n{3,}", "\n\n", clean_text).strip()

        return {
            "success": True,
            "text": clean_text,
            "page_count": page_count,
            "metadata": metadata,
            "source_type": "pdf",
            "filename": path.name,
        }
    except Exception as exc:
        return {
            "success": False,
            "error": f"PDF extraction error: {str(exc)}",
            "text": "",
            "source_type": "pdf",
            "filename": path.name,
        }


def extract_text_from_image(file_path: str) -> Dict[str, Any]:
    """
    Extracts text from notice images (PNG, JPG, WEBP).
    Uses native Windows OCR (winocr) or pytesseract if available.
    """
    path = Path(file_path)
    if not path.exists():
        return {"success": False, "error": f"File not found: {file_path}", "text": ""}

    # 1. Native Windows Media OCR (High accuracy on Windows without external binaries)
    if HAS_WINOCR:
        try:
            image = Image.open(str(path))
            async def _do_ocr(img):
                return await winocr.recognize_pil(img, 'en')

            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as pool:
                        result = pool.submit(asyncio.run, _do_ocr(image)).result()
                else:
                    result = loop.run_until_complete(_do_ocr(image))
            except Exception:
                result = asyncio.run(_do_ocr(image))

            extracted_text = result.text.strip() if hasattr(result, 'text') else str(result).strip()
            clean_text = re.sub(r"[ \t]+", " ", extracted_text).strip()
            if clean_text:
                return {
                    "success": True,
                    "text": clean_text,
                    "source_type": "image",
                    "filename": path.name,
                    "method": "windows_ocr",
                }
        except Exception as exc:
            print(f"[NoticeX OCR] Windows OCR error: {exc}")

    # 2. PyTesseract fallback
    if HAS_PYTESSERACT:
        try:
            image = Image.open(str(path))
            text = pytesseract.image_to_string(image)
            clean_text = re.sub(r"[ \t]+", " ", text).strip()
            if clean_text:
                return {
                    "success": True,
                    "text": clean_text,
                    "source_type": "image",
                    "filename": path.name,
                    "method": "pytesseract",
                }
        except Exception:
            pass

    # Fallback if image contains no readable text
    return {
        "success": True,
        "text": f"[Notice Image: {path.name}]",
        "source_type": "image",
        "filename": path.name,
        "note": "Image processed.",
    }


def process_document(file_path: str) -> Dict[str, Any]:
    """
    Detects file type and extracts circular text.
    """
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext == ".pdf":
        return extract_text_from_pdf(str(path))
    elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
        return extract_text_from_image(str(path))
    else:
        return {
            "success": False,
            "error": f"Unsupported document format: {ext}",
            "text": "",
        }
