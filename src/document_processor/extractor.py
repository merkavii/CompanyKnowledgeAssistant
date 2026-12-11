from dataclasses import dataclass
from io import BytesIO
import os
import shutil
from typing import List, Optional

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
import pytesseract


SUPPORTED_TEXT_EXTENSIONS = {".txt"}
SUPPORTED_PDF_EXTENSIONS = {".pdf"}
SUPPORTED_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff", ".tif"}
SUPPORTED_EXTENSIONS = (
    SUPPORTED_TEXT_EXTENSIONS | SUPPORTED_PDF_EXTENSIONS | SUPPORTED_IMAGE_EXTENSIONS
)


@dataclass
class ExtractedSection:
    """Represents extracted text and optional 1-based page number from a file."""

    text: str
    page_number: Optional[int] = None


def _configure_tesseract() -> None:
    """Locate the Tesseract binary if it is not already configured on PATH."""
    if shutil.which("tesseract"):
        return

    candidate_paths = [
        r"D:\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for candidate in candidate_paths:
        if os.path.exists(candidate):
            pytesseract.pytesseract.tesseract_cmd = candidate
            return


def _resolve_ocr_language() -> Optional[str]:
    """Choose the best available Tesseract OCR language pack (preferring eng+fas)."""
    try:
        available = set(pytesseract.get_languages(config=""))
    except Exception:
        return "eng"

    preferred = [lang for lang in ("eng", "fas") if lang in available]
    if preferred:
        return "+".join(preferred)
    return None


def _ocr_pil_image(image: Image.Image) -> str:
    """Run OCR on a PIL Image after normalizing orientation and color mode."""
    _configure_tesseract()
    normalized = ImageOps.exif_transpose(image)
    if normalized.mode not in ("RGB", "L"):
        normalized = normalized.convert("RGB")

    lang = _resolve_ocr_language()
    kwargs = {"lang": lang} if lang else {}
    return pytesseract.image_to_string(normalized, **kwargs).strip()


def extract_text_from_image(file_path: str) -> str:
    """Extract text from an image file using Tesseract OCR."""
    try:
        with Image.open(file_path) as img:
            return _ocr_pil_image(img)
    except UnidentifiedImageError as exc:
        raise ValueError("Uploaded file is not a valid or readable image.") from exc


def extract_sections_from_pdf(file_path: str) -> List[ExtractedSection]:
    """Extract text per page from a PDF, falling back to OCR on embedded images per page."""
    reader = PdfReader(file_path)
    sections: List[ExtractedSection] = []

    for page_idx, page in enumerate(reader.pages, start=1):
        page_text = (page.extract_text() or "").strip()
        if page_text:
            sections.append(ExtractedSection(text=page_text, page_number=page_idx))
            continue

        # Per-page fallback for scanned / image-only pages
        ocr_parts: List[str] = []
        for image_file in getattr(page, "images", []):
            try:
                with Image.open(BytesIO(image_file.data)) as img:
                    extracted = _ocr_pil_image(img)
                    if extracted:
                        ocr_parts.append(extracted)
            except Exception:
                continue

        if ocr_parts:
            sections.append(
                ExtractedSection(text="\n".join(ocr_parts), page_number=page_idx)
            )

    return sections


def extract_text_from_pdf(file_path: str) -> str:
    """Extract combined text from all pages of a PDF."""
    return "\n".join(section.text for section in extract_sections_from_pdf(file_path))


def extract_sections_from_file(file_path: str) -> List[ExtractedSection]:
    """Extract structured sections (with optional page numbers) from TXT, PDF, or image."""
    file_extension = os.path.splitext(file_path)[1].lower()

    if file_extension in SUPPORTED_TEXT_EXTENSIONS:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read().strip()
        return [ExtractedSection(text=content)] if content else []

    if file_extension in SUPPORTED_PDF_EXTENSIONS:
        return extract_sections_from_pdf(file_path)

    if file_extension in SUPPORTED_IMAGE_EXTENSIONS:
        content = extract_text_from_image(file_path).strip()
        return [ExtractedSection(text=content)] if content else []

    supported_list = ", ".join(sorted(SUPPORTED_EXTENSIONS))
    raise ValueError(
        f"Unsupported file format '{file_extension}'. Supported formats: {supported_list}"
    )


def extract_text_from_file(file_path: str) -> str:
    """Extract plain text content from a supported TXT, PDF, or image file."""
    return "\n".join(section.text for section in extract_sections_from_file(file_path))
