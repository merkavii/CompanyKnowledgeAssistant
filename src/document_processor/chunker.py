import re
import uuid
from typing import Iterable, List
from src.core.models import Document, Chunk


class TextChunker:
    """Split documents into coherent chunks along paragraph, sentence, and word boundaries."""

    DEFAULT_SEPARATORS = ("\n\n", "\n", ". ", "؟ ", "! ", "؛ ", " ")

    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 80):
        if chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer.")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError("chunk_overlap must be >= 0 and strictly less than chunk_size.")

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    @staticmethod
    def _normalize_text(text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def _split_recursive(self, text: str, separators: tuple[str, ...]) -> List[str]:
        """Recursively break text into segments no longer than chunk_size."""
        text = text.strip()
        if not text:
            return []
        if len(text) <= self.chunk_size:
            return [text]

        if not separators:
            # Hard fallback only when a single unbreakable token exceeds chunk_size
            return [
                text[i : i + self.chunk_size]
                for i in range(0, len(text), self.chunk_size)
            ]

        sep = separators[0]
        parts = text.split(sep)
        if len(parts) == 1:
            return self._split_recursive(text, separators[1:])

        segments: List[str] = []
        keep_sep = sep if sep.strip() else ""
        for idx, part in enumerate(parts):
            piece = part.strip()
            if not piece:
                continue
            if keep_sep and idx < len(parts) - 1:
                piece = f"{piece}{keep_sep.strip()}"

            if len(piece) <= self.chunk_size:
                segments.append(piece)
            else:
                segments.extend(self._split_recursive(piece, separators[1:]))

        return segments

    def _tail_overlap(self, text: str) -> str:
        """Extract up to chunk_overlap trailing characters aligned to a word boundary."""
        if self.chunk_overlap <= 0 or not text:
            return ""
        if len(text) <= self.chunk_overlap:
            return text

        candidate = text[-self.chunk_overlap :]
        first_space = candidate.find(" ")
        if first_space != -1 and first_space < len(candidate) - 1:
            candidate = candidate[first_space + 1 :]
        return candidate.strip()

    def split_document(self, doc: Document) -> List[Chunk]:
        normalized = self._normalize_text(doc.content)
        if not normalized:
            return []

        segments = self._split_recursive(normalized, self.DEFAULT_SEPARATORS)
        merged_texts: List[str] = []
        current = ""

        for seg in segments:
            if not current:
                current = seg
                continue

            candidate = f"{current} {seg}"
            if len(candidate) <= self.chunk_size:
                current = candidate
            else:
                merged_texts.append(current)
                overlap = self._tail_overlap(current)
                if overlap and len(overlap) + 1 + len(seg) <= self.chunk_size:
                    current = f"{overlap} {seg}"
                else:
                    current = seg

        if current:
            merged_texts.append(current)

        return [
            Chunk(
                id=str(uuid.uuid4()),
                text=chunk_text,
                metadata=doc.metadata.model_copy(),
            )
            for chunk_text in merged_texts
            if chunk_text.strip()
        ]

    def split_documents(self, docs: Iterable[Document]) -> List[Chunk]:
        all_chunks: List[Chunk] = []
        for doc in docs:
            all_chunks.extend(self.split_document(doc))
        return all_chunks
