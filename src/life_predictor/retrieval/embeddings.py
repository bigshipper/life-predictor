"""Embedding engine: sentence-transformers all-MiniLM-L6-v2 (384-dim)."""

from __future__ import annotations

import logging

import numpy as np

logger = logging.getLogger(__name__)

MODEL_NAME = "all-MiniLM-L6-v2"
EMBEDDING_DIM = 384

_model = None


def _get_model():
    """Lazy-load the sentence-transformers model."""
    global _model
    if _model is None:
        logger.info("Loading embedding model: %s", MODEL_NAME)
        from sentence_transformers import SentenceTransformer

        _model = SentenceTransformer(MODEL_NAME)
    return _model


def embed_texts(texts: list[str], batch_size: int = 64) -> np.ndarray:
    """Embed a list of texts. Returns (N, 384) float32 array, L2-normalized."""
    model = _get_model()
    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=len(texts) > 100,
        normalize_embeddings=True,
    )
    return embeddings.astype(np.float32)


def embed_single(text: str) -> np.ndarray:
    """Embed a single text. Returns (384,) float32 array, L2-normalized."""
    return embed_texts([text])[0]
