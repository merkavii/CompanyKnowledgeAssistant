from io import BytesIO
import os
from pathlib import Path

from fastapi import HTTPException
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont
import pytest
from starlette.datastructures import UploadFile

import src.api.main as api_main
from src.core.auth import AuthenticatedUser
from src.document_processor.chunker import TextChunker
from src.document_processor.extractor import extract_text_from_file
from src.retrieval.vector_store import LocalPersistentVectorStore


class _StubEmbedder:
    def embed_text(self, text: str):
        return [0.1] * 384

    def embed_batch(self, texts):
        return [[0.1] * 384 for _ in texts]


def _create_text_image(path: Path, text: str) -> None:
    """Create a high-contrast image containing large readable text for OCR tests."""
    img = Image.new("RGB", (1000, 260), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 48)
    except OSError:
        font = ImageFont.load_default(size=36)
    draw.text((40, 90), text, fill="black", font=font)
    img.save(path)


def _create_text_pdf(path: Path, text: str) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=14)
    pdf.cell(200, 10, txt=text, ln=True)
    pdf.output(str(path))


def _create_scanned_pdf(path: Path, image_path: Path) -> None:
    pdf = FPDF()
    pdf.add_page()
    pdf.image(str(image_path), x=10, y=20, w=180)
    pdf.output(str(path))


def test_extract_text_from_txt(tmp_path: Path):
    txt_file = tmp_path / "note.txt"
    txt_file.write_text("Remote work is allowed 3 days a week.", encoding="utf-8")

    extracted = extract_text_from_file(str(txt_file))
    assert "Remote work is allowed 3 days a week." in extracted


def test_extract_text_from_pdf(tmp_path: Path):
    pdf_file = tmp_path / "policy.pdf"
    _create_text_pdf(pdf_file, "Annual leave allowance is 25 days.")

    extracted = extract_text_from_file(str(pdf_file))
    assert "Annual leave allowance is 25 days." in extracted


def test_extract_text_from_png_and_jpg_ocr(tmp_path: Path):
    png_file = tmp_path / "notice.png"
    _create_text_image(png_file, "WIFI PASSWORD GUEST 2026")

    extracted_png = extract_text_from_file(str(png_file))
    assert "WIFI" in extracted_png.upper()
    assert "2026" in extracted_png

    jpg_file = tmp_path / "notice.jpg"
    Image.open(png_file).save(jpg_file, format="JPEG")
    extracted_jpg = extract_text_from_file(str(jpg_file))
    assert "WIFI" in extracted_jpg.upper()
    assert "2026" in extracted_jpg


def test_extract_text_from_scanned_pdf_ocr_fallback(tmp_path: Path):
    img_file = tmp_path / "scan.png"
    _create_text_image(img_file, "EMERGENCY LEAVE 3 DAYS")

    scanned_pdf = tmp_path / "scanned.pdf"
    _create_scanned_pdf(scanned_pdf, img_file)

    extracted = extract_text_from_file(str(scanned_pdf))
    assert "EMERGENCY" in extracted.upper()
    assert "3 DAYS" in extracted.upper()


def test_extract_invalid_image_and_unsupported_extension(tmp_path: Path):
    bad_img = tmp_path / "corrupt.png"
    bad_img.write_bytes(b"not-an-image")
    with pytest.raises(ValueError, match="not a valid"):
        extract_text_from_file(str(bad_img))

    bad_ext = tmp_path / "archive.zip"
    bad_ext.write_bytes(b"PK\x03\x04")
    with pytest.raises(ValueError, match="Unsupported file format"):
        extract_text_from_file(str(bad_ext))


def test_ingest_endpoint_pdf_and_image(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    api_main.embedder = _StubEmbedder()
    api_main.vector_store = LocalPersistentVectorStore(
        storage_dir=str(tmp_path / "vector_store")
    )
    api_main.chunker = TextChunker(chunk_size=150, chunk_overlap=20)

    # Create a test PDF and a test PNG
    pdf_path = tmp_path / "test_policy.pdf"
    _create_text_pdf(pdf_path, "Employees receive a 500 dollar home office budget.")

    img_path = tmp_path / "test_badge.png"
    _create_text_image(img_path, "OFFICE GATE CODE 9876")

    manager_user = AuthenticatedUser(username="manager", roles=["employee", "manager"])

    # 1. Upload PDF
    with open(pdf_path, "rb") as f:
        pdf_upload = UploadFile(filename="test_policy.pdf", file=BytesIO(f.read()))
        pdf_json = api_main.ingest_document(
            file=pdf_upload,
            allowed_roles="employee,manager",
            current_user=manager_user,
        )
    assert pdf_json["status"] == "success"
    assert pdf_json["file_type"] == ".pdf"
    assert pdf_json["chunks_created"] >= 1
    assert os.path.exists(tmp_path / "data" / "uploads" / "test_policy.pdf")

    # 2. Upload Image
    with open(img_path, "rb") as f:
        img_upload = UploadFile(filename="test_badge.png", file=BytesIO(f.read()))
        img_json = api_main.ingest_document(
            file=img_upload,
            allowed_roles="devops",
            current_user=manager_user,
        )
    assert img_json["status"] == "success"
    assert img_json["file_type"] == ".png"
    assert img_json["chunks_created"] >= 1
    assert img_json["assigned_roles"] == ["devops"]
    assert os.path.exists(tmp_path / "data" / "uploads" / "test_badge.png")

    # 3. Unsupported extension raises HTTP 400 (not 500)
    bad_upload = UploadFile(filename="malware.exe", file=BytesIO(b"binary"))
    with pytest.raises(HTTPException) as exc_info:
        api_main.ingest_document(
            file=bad_upload,
            allowed_roles="employee",
            current_user=manager_user,
        )
    assert exc_info.value.status_code == 400
