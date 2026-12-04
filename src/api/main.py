from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from typing import List
import os
import shutil
from fastapi.middleware.cors import CORSMiddleware
from src.core.models import Document, DocumentMetadata
from src.document_processor.chunker import TextChunker
from src.document_processor.extractor import (
    SUPPORTED_EXTENSIONS,
    extract_text_from_file,
)
from src.retrieval.vector_store import LocalPersistentVectorStore
from src.generation.generator import AnswerGenerator

app = FastAPI(
    title="Company Knowledge Assistant API",
    description="Enterprise RAG System with RBAC, Citations, and Document Ingestion",
    version="1.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # برای محیط توسعه همه را باز می‌گذاریم
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# نمونه‌سازی سراسری اجزا
embedder = None
vector_store = None
generator = None
chunker = None

@app.on_event("startup")
def startup_event():
    global embedder, vector_store, generator, chunker
    from src.retrieval.embedder import DocumentEmbedder
    print("Initializing RAG components for FastAPI...")
    embedder = DocumentEmbedder()
    vector_store = LocalPersistentVectorStore()
    generator = AnswerGenerator()
    chunker = TextChunker(chunk_size=150, chunk_overlap=20)
    print("FastAPI RAG Backend is ready with Ingestion Pipeline!")

# مدل‌های ورودی و خروجی برای بخش پرسش
class QueryRequest(BaseModel):
    query: str = Field(..., description="The user question")
    user_roles: List[str] = Field(default=["employee"], description="User roles for RBAC")
    top_k: int = Field(default=2, description="Number of chunks to retrieve")

class QueryResponse(BaseModel):
    answer: str
    sources: List[str]

@app.post("/ask", response_model=QueryResponse)
def ask_question(request: QueryRequest):
    try:
        query_emb = embedder.embed_text(request.query)
        retrieved_results = vector_store.search(
            query_embedding=query_emb,
            top_k=request.top_k,
            allowed_roles=request.user_roles,
            score_threshold=0.3
        )
        
        chunks = [chunk for chunk, score in retrieved_results]
        sources = list(set([chunk.metadata.source_file for chunk in chunks]))
        answer = generator.generate_answer(request.query, chunks)
        
        return QueryResponse(answer=answer, sources=sources)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# جدید: مسیر آپلود و پردازش اسناد جدید (Document & Image Ingestion Endpoint)
@app.post("/ingest")
def ingest_document(
    file: UploadFile = File(...),
    allowed_roles: str = Form("employee,manager", description="Comma-separated roles, e.g. employee,devops")
):
    try:
        safe_filename = os.path.basename(file.filename or "")
        if not safe_filename:
            raise HTTPException(status_code=400, detail="Filename is required.")

        file_extension = os.path.splitext(safe_filename)[1].lower()
        if file_extension not in SUPPORTED_EXTENSIONS:
            supported_str = ", ".join(sorted(SUPPORTED_EXTENSIONS))
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format. Supported formats: {supported_str}",
            )

        os.makedirs("data/uploads", exist_ok=True)
        file_path = os.path.join("data/uploads", safe_filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # استخراج متن از فایل (TXT، PDF متنی/اسکن‌شده، یا تصویر با OCR)
        try:
            content = extract_text_from_file(file_path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if not content.strip():
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty or text could not be extracted.",
            )

        # ساخت آبجکت Document و متادیتا
        roles_list = [role.strip() for role in allowed_roles.split(",") if role.strip()]
        if not roles_list:
            roles_list = ["employee"]

        doc = Document(
            content=content,
            metadata=DocumentMetadata(
                source_file=safe_filename,
                allowed_roles=roles_list
            )
        )

        # تکه‌تکه کردن (Chunking) و تولید بردار
        chunks = chunker.split_document(doc)
        chunk_texts = [chunk.text for chunk in chunks]
        embeddings = embedder.embed_batch(chunk_texts)

        # ذخیره در دیتابیس لوکال
        vector_store.add_chunks(chunks, embeddings)

        return {
            "status": "success",
            "filename": safe_filename,
            "file_type": file_extension,
            "chunks_created": len(chunks),
            "extracted_chars": len(content),
            "assigned_roles": roles_list
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "company-knowledge-assistant"}