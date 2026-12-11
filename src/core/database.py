from typing import Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, Integer, String, Text, create_engine, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base, sessionmaker

from src.core.settings import settings

Base = declarative_base()


class DBChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(String, primary_key=True)
    text = Column(Text, nullable=False)
    source_file = Column(String, index=True, nullable=False)
    allowed_roles = Column(JSONB, nullable=False)
    page_number = Column(Integer, nullable=True)
    content_hash = Column(String, index=True, nullable=True)
    uploaded_at = Column(String, nullable=True)
    embedding = Column(Vector(384))


def get_engine(database_url: Optional[str] = None):
    """Create a SQLAlchemy engine for PostgreSQL/pgvector when configured."""
    url = settings.DATABASE_URL if database_url is None else database_url
    if not url:
        raise ValueError("DATABASE_URL must be configured when using the pgvector backend.")
    return create_engine(url)


def get_session_local(database_url: Optional[str] = None):
    engine = get_engine(database_url)
    return sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db(database_url: Optional[str] = None) -> None:
    """Ensure the pgvector extension and document_chunks table exist."""
    engine = get_engine(database_url)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=engine)
