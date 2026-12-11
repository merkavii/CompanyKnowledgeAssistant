from pydantic import BaseModel, Field
from typing import List, Optional


class DocumentMetadata(BaseModel):
    source_file: str
    allowed_roles: List[str] = Field(default_factory=lambda: ["employee"])
    page_number: Optional[int] = None
    content_hash: Optional[str] = None
    uploaded_at: Optional[str] = None


class Chunk(BaseModel):
    id: str
    text: str
    metadata: DocumentMetadata


class Document(BaseModel):
    content: str
    metadata: DocumentMetadata
