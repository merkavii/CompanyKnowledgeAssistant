from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import os
from typing import Annotated, List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from src.core.auth import (
    DOCUMENT_WRITE_ROLES,
    AuthenticatedUser,
    authenticate_user,
    create_access_token,
    get_current_user,
    require_any_role,
    resolve_authorized_roles,
)
from src.core.models import Document, DocumentMetadata
from src.core.settings import settings
from src.document_processor.chunker import TextChunker
from src.document_processor.extractor import (
    SUPPORTED_EXTENSIONS,
    extract_sections_from_file,
)
from src.generation.generator import AnswerGenerator
from src.retrieval.vector_store import create_vector_store

# نمونه‌سازی سراسری اجزا
embedder = None
vector_store = None
generator = None
chunker = None


def init_rag_components():
    global embedder, vector_store, generator, chunker
    from src.retrieval.embedder import DocumentEmbedder

    print("Initializing RAG components for FastAPI...")
    embedder = DocumentEmbedder()
    vector_store = create_vector_store()
    generator = AnswerGenerator()
    chunker = TextChunker(chunk_size=500, chunk_overlap=80)
    print(f"FastAPI RAG Backend is ready ({settings.VECTOR_STORE_BACKEND} store)!")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_rag_components()
    yield


app = FastAPI(
    title="Company Knowledge Assistant API",
    description="Enterprise RAG System with JWT RBAC, Citations, and Document Ingestion",
    version="1.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # برای محیط توسعه همه را باز می‌گذاریم
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    username: str = Field(..., description="Username")
    password: str = Field(..., description="Password")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    roles: List[str]
    full_name: str = ""


class QueryRequest(BaseModel):
    query: str = Field(..., description="The user question")
    user_roles: Optional[List[str]] = Field(
        default=None,
        description="Optional subset of the authenticated user's roles",
    )
    top_k: int = Field(default=2, description="Number of chunks to retrieve")


class CitationItem(BaseModel):
    source_file: str
    page_number: Optional[int] = None


class QueryResponse(BaseModel):
    answer: str
    sources: List[str]
    citations: List[CitationItem] = Field(default_factory=list)


@app.post("/auth/login", response_model=TokenResponse)
def login(request: LoginRequest):
    user = authenticate_user(request.username, request.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = create_access_token(
        username=user.username,
        roles=user.roles,
        full_name=user.full_name,
    )
    return TokenResponse(
        access_token=token,
        username=user.username,
        roles=user.roles,
        full_name=user.full_name,
    )


@app.get("/auth/me", response_model=AuthenticatedUser)
def get_me(current_user: AuthenticatedUser = Depends(get_current_user)):
    return current_user


@app.post("/ask", response_model=QueryResponse)
def ask_question(
    request: QueryRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
):
    effective_roles = resolve_authorized_roles(current_user, request.user_roles)

    try:
        query_emb = embedder.embed_text(request.query)
        retrieved_results = vector_store.search(
            query_embedding=query_emb,
            top_k=request.top_k,
            allowed_roles=effective_roles,
            score_threshold=0.3,
        )

        chunks = [chunk for chunk, score in retrieved_results]
        sources = list(dict.fromkeys(chunk.metadata.source_file for chunk in chunks))
        seen_citations = set()
        citations: List[CitationItem] = []
        for chunk in chunks:
            key = (chunk.metadata.source_file, chunk.metadata.page_number)
            if key not in seen_citations:
                seen_citations.add(key)
                citations.append(
                    CitationItem(
                        source_file=chunk.metadata.source_file,
                        page_number=chunk.metadata.page_number,
                    )
                )

        answer = generator.generate_answer(request.query, chunks)

        return QueryResponse(answer=answer, sources=sources, citations=citations)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/ingest")
def ingest_document(
    file: UploadFile = File(...),
    allowed_roles: Annotated[
        str,
        Form(description="Comma-separated roles, e.g. employee,devops"),
    ] = "employee,manager",
    replace_existing: Annotated[
        bool,
        Form(description="Replace existing chunks if a document with the same filename exists"),
    ] = False,
    current_user: AuthenticatedUser = Depends(require_any_role(DOCUMENT_WRITE_ROLES)),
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

        file_bytes = file.file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        content_hash = hashlib.sha256(file_bytes).hexdigest()
        file_exists = vector_store.has_source_file(safe_filename)
        existing_by_hash = vector_store.find_by_content_hash(content_hash)

        if not replace_existing:
            if file_exists:
                raise HTTPException(
                    status_code=409,
                    detail=f"Document '{safe_filename}' is already indexed. Enable replace_existing to update it.",
                )
            if existing_by_hash:
                raise HTTPException(
                    status_code=409,
                    detail=f"Identical content is already indexed under '{existing_by_hash}'.",
                )

        os.makedirs("data/uploads", exist_ok=True)
        file_path = os.path.join("data/uploads", safe_filename)
        with open(file_path, "wb") as buffer:
            buffer.write(file_bytes)

        # استخراج متن از فایل (TXT، PDF متنی/اسکن‌شده، یا تصویر با OCR)
        try:
            sections = extract_sections_from_file(file_path)
        except ValueError as exc:
            if not file_exists and os.path.exists(file_path):
                os.remove(file_path)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if not sections or not any(sec.text.strip() for sec in sections):
            if not file_exists and os.path.exists(file_path):
                os.remove(file_path)
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty or text could not be extracted.",
            )

        roles_list = [role.strip() for role in allowed_roles.split(",") if role.strip()]
        if not roles_list:
            roles_list = ["employee"]

        uploaded_at = datetime.now(timezone.utc).isoformat()
        docs = [
            Document(
                content=section.text,
                metadata=DocumentMetadata(
                    source_file=safe_filename,
                    allowed_roles=roles_list,
                    page_number=section.page_number,
                    content_hash=content_hash,
                    uploaded_at=uploaded_at,
                ),
            )
            for section in sections
            if section.text.strip()
        ]

        chunks = chunker.split_documents(docs)
        chunk_texts = [chunk.text for chunk in chunks]
        embeddings = embedder.embed_batch(chunk_texts)

        # جایگزینی ایمن فقط پس از موفقیت استخراج و امبدینگ
        replaced_chunks = 0
        if replace_existing and file_exists:
            replaced_chunks = vector_store.delete_by_source_file(safe_filename)

        vector_store.add_chunks(chunks, embeddings)

        total_chars = sum(len(sec.text) for sec in sections)
        return {
            "status": "success",
            "filename": safe_filename,
            "file_type": file_extension,
            "chunks_created": len(chunks),
            "replaced_chunks": replaced_chunks,
            "extracted_chars": total_chars,
            "pages_processed": len(docs),
            "content_hash": content_hash,
            "assigned_roles": roles_list,
            "uploaded_by": current_user.username,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/documents")
def list_documents(current_user: AuthenticatedUser = Depends(get_current_user)):
    all_documents = vector_store.list_documents()
    if "admin" in current_user.roles:
        visible_documents = all_documents
    else:
        user_roles_set = set(current_user.roles)
        visible_documents = [
            doc
            for doc in all_documents
            if any(role in user_roles_set for role in doc.get("allowed_roles", []))
        ]

    return {
        "documents": visible_documents,
        "total_documents": len(visible_documents),
        "total_chunks": sum(doc["chunk_count"] for doc in visible_documents),
    }


@app.delete("/documents/{filename}")
def delete_document(
    filename: str,
    current_user: AuthenticatedUser = Depends(require_any_role(DOCUMENT_WRITE_ROLES)),
):
    safe_filename = os.path.basename(filename)
    if not safe_filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    deleted_chunks = vector_store.delete_by_source_file(safe_filename)
    if deleted_chunks == 0:
        raise HTTPException(status_code=404, detail=f"Document '{safe_filename}' not found.")

    upload_path = os.path.join("data/uploads", safe_filename)
    if os.path.exists(upload_path):
        os.remove(upload_path)

    return {
        "status": "deleted",
        "filename": safe_filename,
        "chunks_deleted": deleted_chunks,
        "deleted_by": current_user.username,
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "company-knowledge-assistant",
        "vector_store_backend": settings.VECTOR_STORE_BACKEND,
    }
