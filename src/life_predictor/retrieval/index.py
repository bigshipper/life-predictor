"""FAISS index for vector similarity search over message embeddings."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import faiss
import numpy as np

from life_predictor.constants import CACHE_DIR
from life_predictor.retrieval.embeddings import EMBEDDING_DIM

logger = logging.getLogger(__name__)

INDEX_PATH = CACHE_DIR / "faiss.index"
META_DB_PATH = CACHE_DIR / "embeddings_meta.sqlite"


class RetrievalIndex:
    """FAISS IndexFlatIP for cosine similarity (vectors are L2-normalized)."""

    def __init__(
        self,
        index_path: Path | None = None,
        meta_path: Path | None = None,
    ):
        self.index_path = index_path or INDEX_PATH
        self.meta_path = meta_path or META_DB_PATH
        self._index: faiss.IndexFlatIP | None = None
        self._meta_conn: sqlite3.Connection | None = None
        self._init()

    def _init(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.meta_path.parent.mkdir(parents=True, exist_ok=True)

        # Load or create FAISS index
        if self.index_path.exists():
            self._index = faiss.read_index(str(self.index_path))
            logger.info("Loaded FAISS index with %d vectors", self._index.ntotal)
        else:
            self._index = faiss.IndexFlatIP(EMBEDDING_DIM)

        # Init metadata DB
        self._meta_conn = sqlite3.connect(str(self.meta_path))
        self._meta_conn.execute(
            """CREATE TABLE IF NOT EXISTS vector_map (
                vector_id INTEGER PRIMARY KEY,
                event_id INTEGER NOT NULL,
                counterparty_id TEXT,
                text_preview TEXT
            )"""
        )
        self._meta_conn.commit()

    def add(
        self,
        embeddings: np.ndarray,
        event_ids: list[int],
        counterparty_ids: list[str] | None = None,
        text_previews: list[str] | None = None,
    ) -> None:
        """Add embeddings to the index with metadata."""
        start_id = self._index.ntotal
        self._index.add(embeddings)

        rows = []
        for i, eid in enumerate(event_ids):
            vid = start_id + i
            cid = counterparty_ids[i] if counterparty_ids else None
            preview = text_previews[i][:200] if text_previews and text_previews[i] else None
            rows.append((vid, eid, cid, preview))

        self._meta_conn.executemany(
            "INSERT OR REPLACE INTO vector_map (vector_id, event_id, counterparty_id, text_preview) VALUES (?, ?, ?, ?)",
            rows,
        )
        self._meta_conn.commit()
        logger.info("Added %d vectors (total: %d)", len(event_ids), self._index.ntotal)

    def search(
        self, query_embedding: np.ndarray, k: int = 10
    ) -> list[dict]:
        """Search for similar messages. Returns list of {event_id, counterparty_id, text_preview, score}."""
        if self._index.ntotal == 0:
            return []

        query = query_embedding.reshape(1, -1).astype(np.float32)
        scores, indices = self._index.search(query, min(k, self._index.ntotal))

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue
            row = self._meta_conn.execute(
                "SELECT event_id, counterparty_id, text_preview FROM vector_map WHERE vector_id = ?",
                (int(idx),),
            ).fetchone()
            if row:
                results.append({
                    "event_id": row[0],
                    "counterparty_id": row[1],
                    "text_preview": row[2],
                    "score": float(score),
                })

        return results

    @property
    def size(self) -> int:
        return self._index.ntotal if self._index else 0

    def save(self) -> None:
        if self._index:
            faiss.write_index(self._index, str(self.index_path))
            logger.info("Saved FAISS index (%d vectors)", self._index.ntotal)

    def close(self) -> None:
        self.save()
        if self._meta_conn:
            self._meta_conn.close()
