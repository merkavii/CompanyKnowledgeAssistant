from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import or_

from src.core.database import DBChunk, get_session_local, init_db
from src.core.models import Chunk, DocumentMetadata


class PgVectorStore:
    """PostgreSQL + pgvector backend sharing the LocalPersistentVectorStore interface."""

    def __init__(self, database_url: Optional[str] = None, auto_init: bool = True):
        if auto_init:
            init_db(database_url)
        self._session_factory = get_session_local(database_url)

    @property
    def chunks(self) -> List[Chunk]:
        with self._session_factory() as session:
            rows = session.query(DBChunk).all()
            return [self._row_to_chunk(row) for row in rows]

    @staticmethod
    def _row_to_chunk(row: DBChunk) -> Chunk:
        return Chunk(
            id=row.id,
            text=row.text,
            metadata=DocumentMetadata(
                source_file=row.source_file,
                allowed_roles=list(row.allowed_roles or []),
                page_number=row.page_number,
                content_hash=row.content_hash,
                uploaded_at=row.uploaded_at,
            ),
        )

    def count_chunks(self) -> int:
        with self._session_factory() as session:
            return session.query(DBChunk).count()

    def add_chunks(self, chunks: List[Chunk], embeddings: List[List[float]]):
        if not chunks:
            return
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks must match number of embeddings.")

        with self._session_factory() as session:
            for chunk, embedding in zip(chunks, embeddings):
                session.add(
                    DBChunk(
                        id=chunk.id,
                        text=chunk.text,
                        source_file=chunk.metadata.source_file,
                        allowed_roles=chunk.metadata.allowed_roles,
                        page_number=chunk.metadata.page_number,
                        content_hash=chunk.metadata.content_hash,
                        uploaded_at=chunk.metadata.uploaded_at,
                        embedding=embedding,
                    )
                )
            session.commit()

    def has_source_file(self, source_file: str) -> bool:
        with self._session_factory() as session:
            return (
                session.query(DBChunk.id)
                .filter(DBChunk.source_file == source_file)
                .first()
                is not None
            )

    def find_by_content_hash(self, content_hash: str) -> Optional[str]:
        if not content_hash:
            return None
        with self._session_factory() as session:
            row = (
                session.query(DBChunk.source_file)
                .filter(DBChunk.content_hash == content_hash)
                .first()
            )
            return row[0] if row else None

    def delete_by_source_file(self, source_file: str) -> int:
        with self._session_factory() as session:
            deleted = (
                session.query(DBChunk)
                .filter(DBChunk.source_file == source_file)
                .delete(synchronize_session=False)
            )
            session.commit()
            return int(deleted or 0)

    def list_documents(self) -> List[Dict[str, Any]]:
        grouped: Dict[str, Dict[str, Any]] = {}
        with self._session_factory() as session:
            rows = session.query(
                DBChunk.source_file,
                DBChunk.allowed_roles,
                DBChunk.page_number,
                DBChunk.content_hash,
                DBChunk.uploaded_at,
            ).all()

        for source_file, allowed_roles, page_number, content_hash, uploaded_at in rows:
            entry = grouped.get(source_file)
            if entry is None:
                entry = {
                    "source_file": source_file,
                    "chunk_count": 0,
                    "allowed_roles": list(allowed_roles or []),
                    "pages": set(),
                    "content_hash": content_hash,
                    "uploaded_at": uploaded_at,
                }
                grouped[source_file] = entry

            entry["chunk_count"] += 1
            for role in allowed_roles or []:
                if role not in entry["allowed_roles"]:
                    entry["allowed_roles"].append(role)
            if page_number is not None:
                entry["pages"].add(page_number)
            if not entry["content_hash"] and content_hash:
                entry["content_hash"] = content_hash
            if not entry["uploaded_at"] and uploaded_at:
                entry["uploaded_at"] = uploaded_at

        documents = []
        for entry in grouped.values():
            entry["pages"] = sorted(entry["pages"])
            documents.append(entry)
        return documents

    def search(
        self,
        query_embedding: List[float],
        top_k: int = 2,
        allowed_roles: Optional[List[str]] = None,
        score_threshold: float = 0.3,
    ) -> List[Tuple[Chunk, float]]:
        distance_expr = DBChunk.embedding.cosine_distance(query_embedding)
        max_distance = 1.0 - score_threshold

        with self._session_factory() as session:
            query = session.query(DBChunk, distance_expr.label("distance")).filter(
                distance_expr <= max_distance
            )
            if allowed_roles:
                role_filters = [
                    DBChunk.allowed_roles.contains([role]) for role in allowed_roles
                ]
                query = query.filter(or_(*role_filters))

            rows = query.order_by(distance_expr.asc()).limit(top_k).all()
            return [
                (self._row_to_chunk(row), float(1.0 - distance))
                for row, distance in rows
            ]
