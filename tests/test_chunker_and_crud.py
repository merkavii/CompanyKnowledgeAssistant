from io import BytesIO
import json
import os
from pathlib import Path

from fastapi import HTTPException
from fpdf import FPDF
import numpy as np
import pytest
from starlette.datastructures import UploadFile

import src.api.main as api_main
from src.core.auth import AuthenticatedUser
from src.core.models import Document, DocumentMetadata
from src.document_processor.chunker import TextChunker
from src.document_processor.extractor import extract_sections_from_file
from src.retrieval.vector_store import LocalPersistentVectorStore


class _StubEmbedder:
    def embed_text(self, text: str):
        return [0.5] * 384

    def embed_batch(self, texts):
        return [[0.5] * 384 for _ in texts]


class _StubGenerator:
    def generate_answer(self, query: str, chunks):
        return f"Answered based on {len(chunks)} chunks."


def _create_multipage_pdf(path: Path, pages: list[str]) -> None:
    pdf = FPDF()
    pdf.set_font("Arial", size=12)
    for page_text in pages:
        pdf.add_page()
        pdf.multi_cell(180, 10, txt=page_text)
    pdf.output(str(path))


def test_smart_chunker_respects_sentence_and_word_boundaries():
    text = (
        "Employees can work remotely up to three days per week with manager approval. "
        "Every full-time employee receives twenty five days of paid leave annually. "
        "The home office stipend covers ergonomic chairs and external monitors up to five hundred dollars."
    )
    chunker = TextChunker(chunk_size=110, chunk_overlap=25)
    doc = Document(
        content=text,
        metadata=DocumentMetadata(source_file="hr.pdf", allowed_roles=["employee"], page_number=2),
    )

    chunks = chunker.split_document(doc)
    assert len(chunks) >= 2
    for chunk in chunks:
        assert len(chunk.text) <= 110
        assert chunk.metadata.page_number == 2
        # No broken partial leading fragments from mid-word cuts
        assert not chunk.text.startswith("mployees")
        assert not chunk.text.startswith("loyees")
        assert chunk.text[0].isalnum()


def test_smart_chunker_supports_persian_sentences():
    text = (
        "ساعت کاری شرکت از ۹ صبح تا ۵ عصر است. "
        "آیا دورکاری در روزهای پنجشنبه مجاز است؟ "
        "بله؛ با تایید مدیر مستقیم امکان دورکاری وجود دارد."
    )
    chunker = TextChunker(chunk_size=65, chunk_overlap=15)
    doc = Document(
        content=text,
        metadata=DocumentMetadata(source_file="fa_policy.txt", allowed_roles=["employee"]),
    )

    chunks = chunker.split_document(doc)
    assert len(chunks) >= 2
    assert all(len(c.text) <= 65 for c in chunks)


def test_multipage_pdf_extracts_page_numbers(tmp_path: Path):
    pdf_path = tmp_path / "handbook.pdf"
    _create_multipage_pdf(
        pdf_path,
        [
            "Page one covers onboarding steps and company values.",
            "Page two covers emergency leave and vacation requests.",
        ],
    )

    sections = extract_sections_from_file(str(pdf_path))
    assert len(sections) == 2
    assert sections[0].page_number == 1
    assert "onboarding" in sections[0].text.lower()
    assert sections[1].page_number == 2
    assert "emergency leave" in sections[1].text.lower()


def test_legacy_chunks_json_loads_without_new_fields(tmp_path: Path):
    store_dir = tmp_path / "vector_store"
    store_dir.mkdir()
    legacy_chunks = [
        {
            "id": "legacy-1",
            "text": "Legacy policy chunk.",
            "metadata": {"source_file": "legacy.txt", "allowed_roles": ["employee"]},
        }
    ]
    (store_dir / "chunks.json").write_text(json.dumps(legacy_chunks), encoding="utf-8")
    np.save(store_dir / "embeddings.npy", np.array([[0.1] * 384]))

    store = LocalPersistentVectorStore(storage_dir=str(store_dir))
    assert len(store.chunks) == 1
    assert store.chunks[0].metadata.page_number is None
    assert store.chunks[0].metadata.content_hash is None


def test_ingest_deduplication_replace_list_and_delete(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    api_main.embedder = _StubEmbedder()
    api_main.generator = _StubGenerator()
    api_main.vector_store = LocalPersistentVectorStore(
        storage_dir=str(tmp_path / "vector_store")
    )
    api_main.chunker = TextChunker(chunk_size=500, chunk_overlap=80)

    pdf_path = tmp_path / "guide.pdf"
    _create_multipage_pdf(
        pdf_path,
        [
            "Welcome to Acme Corp. Working hours are 9 AM to 5 PM.",
            "Travel expenses require receipts submitted within 14 days.",
        ],
    )
    pdf_bytes = pdf_path.read_bytes()

    manager_user = AuthenticatedUser(username="manager", roles=["employee", "manager"])

    # 1. Initial ingest
    res1 = api_main.ingest_document(
        file=UploadFile(filename="guide.pdf", file=BytesIO(pdf_bytes)),
        allowed_roles="employee,manager",
        replace_existing=False,
        current_user=manager_user,
    )
    assert res1["status"] == "success"
    assert res1["pages_processed"] == 2
    assert res1["replaced_chunks"] == 0

    # 2. Duplicate same filename -> HTTP 409
    with pytest.raises(HTTPException) as exc_dup_name:
        api_main.ingest_document(
            file=UploadFile(filename="guide.pdf", file=BytesIO(pdf_bytes)),
            allowed_roles="employee",
            replace_existing=False,
            current_user=manager_user,
        )
    assert exc_dup_name.value.status_code == 409

    # 3. Duplicate content under different filename -> HTTP 409
    with pytest.raises(HTTPException) as exc_dup_hash:
        api_main.ingest_document(
            file=UploadFile(filename="guide_copy.pdf", file=BytesIO(pdf_bytes)),
            allowed_roles="employee",
            replace_existing=False,
            current_user=manager_user,
        )
    assert exc_dup_hash.value.status_code == 409

    # 4. Update existing document with replace_existing=True
    updated_pdf = tmp_path / "guide_v2.pdf"
    _create_multipage_pdf(updated_pdf, ["Updated single page policy for Acme Corp."])
    res_replace = api_main.ingest_document(
        file=UploadFile(filename="guide.pdf", file=BytesIO(updated_pdf.read_bytes())),
        allowed_roles="manager",
        replace_existing=True,
        current_user=manager_user,
    )
    assert res_replace["status"] == "success"
    assert res_replace["replaced_chunks"] == res1["chunks_created"]
    assert res_replace["pages_processed"] == 1

    # 5. List documents (filtered by user roles)
    docs_res = api_main.list_documents(current_user=manager_user)
    assert docs_res["total_documents"] == 1
    doc_entry = docs_res["documents"][0]
    assert doc_entry["source_file"] == "guide.pdf"
    assert doc_entry["allowed_roles"] == ["manager"]
    assert doc_entry["pages"] == [1]

    # 6. Ask returns page-level citation
    ask_res = api_main.ask_question(
        api_main.QueryRequest(query="What is the policy?", user_roles=["manager"], top_k=2),
        current_user=manager_user,
    )
    assert ask_res.sources == ["guide.pdf"]
    assert len(ask_res.citations) == 1
    assert ask_res.citations[0].source_file == "guide.pdf"
    assert ask_res.citations[0].page_number == 1

    # 7. Delete document removes vector chunks and uploaded file
    del_res = api_main.delete_document("guide.pdf", current_user=manager_user)
    assert del_res["status"] == "deleted"
    assert del_res["chunks_deleted"] == res_replace["chunks_created"]
    assert not os.path.exists(tmp_path / "data" / "uploads" / "guide.pdf")
    assert api_main.list_documents(current_user=manager_user)["total_documents"] == 0

    # 8. Deleting non-existent document -> HTTP 404
    with pytest.raises(HTTPException) as exc_missing:
        api_main.delete_document("guide.pdf", current_user=manager_user)
    assert exc_missing.value.status_code == 404
