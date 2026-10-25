from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from pydantic import BaseModel, Field
from typing import List
import shutil
import os
from pypdf import PdfReader
from src.core.models import Document, DocumentMetadata
from src.document_processor.chunker import TextChunker
from src.retrieval.embedder import DocumentEmbedder
from src.retrieval.vector_store import LocalPersistentVectorStore
from src.generation.generator import AnswerGenerator

app = FastAPI(
    title="Company Knowledge Assistant API",
    description="Enterprise RAG System with RBAC, Citations, and Document Ingestion",
    version="1.1.0"
)

# نمونه‌سازی سراسری اجزا
embedder = None
vector_store = None
generator = None
chunker = None

@app.on_event("startup")
def startup_event():
    global embedder, vector_store, generator, chunker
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

# جدید: مسیر آپلود و پردازش اسناد جدید (Document Ingestion Endpoint)
@app.post("/ingest")
def ingest_document(
    file: UploadFile = File(...),
    allowed_roles: str = Form("employee,manager", description="Comma-separated roles, e.g. employee,devops")
):
    try:
        os.makedirs("data/uploads", exist_ok=True)
        file_path = os.path.join("data/uploads", file.filename)
        
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
            
        # استخراج متن بر اساس پسوند فایل (PDF یا TXT)
        content = ""
        file_extension = os.path.splitext(file.filename)[1].lower()
        
        if file_extension == ".pdf":
            reader = PdfReader(file_path)
            for page in reader.pages:
                text = page.extract_text()
                if text:
                    content += text + "\n"
        elif file_extension == ".txt":
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        else:
            raise HTTPException(status_code=400, detail="Unsupported file format. Only .txt and .pdf are allowed.")
            
        if not content.strip():
            raise HTTPException(status_code=400, detail="Uploaded file is empty or text could not be extracted.")
            
        # ساخت آبجکت Document و متادیتا
        roles_list = [role.strip() for role in allowed_roles.split(",")]
        doc = Document(
            content=content,
            metadata=DocumentMetadata(
                source_file=file.filename,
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
            "filename": file.filename,
            "file_type": file_extension,
            "chunks_created": len(chunks),
            "assigned_roles": roles_list
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
@app.get("/health")
def health_check():
    return {"status": "healthy", "service": "company-knowledge-assistant"}