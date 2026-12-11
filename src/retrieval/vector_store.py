import json
import os
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from src.core.models import Chunk
from src.core.settings import settings


class LocalPersistentVectorStore:
    def __init__(self, storage_dir: str = "data/vector_store", embedding_dim: int = 384):
        self.storage_dir = storage_dir
        self.chunks_file = os.path.join(storage_dir, "chunks.json")
        self.embeddings_file = os.path.join(storage_dir, "embeddings.npy")
        self.embedding_dim = embedding_dim

        os.makedirs(storage_dir, exist_ok=True)

        self.chunks: List[Chunk] = []
        self.embeddings: np.ndarray = np.empty((0, embedding_dim))

        self._load_from_disk()

    def _load_from_disk(self):
        if os.path.exists(self.chunks_file) and os.path.exists(self.embeddings_file):
            with open(self.chunks_file, "r", encoding="utf-8") as f:
                chunks_data = json.load(f)
                self.chunks = [Chunk(**data) for data in chunks_data]

            loaded_embeddings = np.load(self.embeddings_file)
            if loaded_embeddings.size == 0:
                self.embeddings = np.empty((0, self.embedding_dim))
            else:
                self.embeddings = loaded_embeddings
            print(f"✅ Loaded {len(self.chunks)} chunks from local disk ({self.storage_dir}).")

    def count_chunks(self) -> int:
        return len(self.chunks)

    def _save_to_disk(self):
        with open(self.chunks_file, "w", encoding="utf-8") as f:
            json.dump(
                [chunk.model_dump() for chunk in self.chunks],
                f,
                ensure_ascii=False,
                indent=2,
            )

        np.save(self.embeddings_file, self.embeddings)

    def add_chunks(self, chunks: List[Chunk], embeddings: List[List[float]]):
        if not chunks:
            return
        if len(chunks) != len(embeddings):
            raise ValueError("Number of chunks must match number of embeddings.")

        self.chunks.extend(chunks)
        emb_array = np.array(embeddings)
        if self.embeddings.shape[0] == 0:
            self.embeddings = emb_array
        else:
            self.embeddings = np.vstack([self.embeddings, emb_array])

        self._save_to_disk()

    def has_source_file(self, source_file: str) -> bool:
        return any(chunk.metadata.source_file == source_file for chunk in self.chunks)

    def find_by_content_hash(self, content_hash: str) -> Optional[str]:
        if not content_hash:
            return None
        for chunk in self.chunks:
            if chunk.metadata.content_hash == content_hash:
                return chunk.metadata.source_file
        return None

    def delete_by_source_file(self, source_file: str) -> int:
        keep_indices = [
            idx
            for idx, chunk in enumerate(self.chunks)
            if chunk.metadata.source_file != source_file
        ]
        deleted_count = len(self.chunks) - len(keep_indices)
        if deleted_count == 0:
            return 0

        self.chunks = [self.chunks[idx] for idx in keep_indices]
        if keep_indices and self.embeddings.shape[0] > 0:
            self.embeddings = self.embeddings[keep_indices]
        else:
            self.embeddings = np.empty((0, self.embedding_dim))

        self._save_to_disk()
        return deleted_count

    def list_documents(self) -> List[Dict[str, Any]]:
        grouped: Dict[str, Dict[str, Any]] = {}
        for chunk in self.chunks:
            meta = chunk.metadata
            entry = grouped.get(meta.source_file)
            if entry is None:
                entry = {
                    "source_file": meta.source_file,
                    "chunk_count": 0,
                    "allowed_roles": list(meta.allowed_roles),
                    "pages": set(),
                    "content_hash": meta.content_hash,
                    "uploaded_at": meta.uploaded_at,
                }
                grouped[meta.source_file] = entry

            entry["chunk_count"] += 1
            for role in meta.allowed_roles:
                if role not in entry["allowed_roles"]:
                    entry["allowed_roles"].append(role)
            if meta.page_number is not None:
                entry["pages"].add(meta.page_number)
            if not entry["content_hash"] and meta.content_hash:
                entry["content_hash"] = meta.content_hash
            if not entry["uploaded_at"] and meta.uploaded_at:
                entry["uploaded_at"] = meta.uploaded_at

        documents = []
        for entry in grouped.values():
            entry["pages"] = sorted(entry["pages"])
            documents.append(entry)
        return documents

    def search(
        self,
        query_embedding: List[float],
        top_k: int = 2,
        allowed_roles: List[str] = None,
        score_threshold: float = 0.3,
    ) -> List[Tuple[Chunk, float]]:
        if len(self.chunks) == 0:
            return []

        q_vec = np.array(query_embedding)
        similarities = np.dot(self.embeddings, q_vec)
        top_indices = np.argsort(similarities)[::-1]

        results = []
        for idx in top_indices:
            score = similarities[idx]
            chunk = self.chunks[idx]

            if score < score_threshold:
                break

            if allowed_roles:
                has_access = any(
                    role in chunk.metadata.allowed_roles for role in allowed_roles
                )
                if not has_access:
                    continue

            results.append((chunk, score))
            if len(results) == top_k:
                break

        return results


def create_vector_store():
    """Instantiate the configured vector store backend ('local' or 'pgvector')."""
    if settings.VECTOR_STORE_BACKEND == "pgvector":
        from src.retrieval.pg_vector_store import PgVectorStore

        return PgVectorStore()
    return LocalPersistentVectorStore()
