from __future__ import annotations

import hashlib
import math
import os
import threading
from typing import Any

from app.services.utils import get_logger


logger = get_logger(__name__)

EMBEDDING_DIMENSION = 384
MAX_EMBEDDING_CHARS = 10_000

_MODEL = None
_MODEL_NAME = None
_MODEL_LOCK = threading.Lock()


def _norm(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(component * component for component in vector))
    if length == 0:
        return [0.0] * len(vector)
    return [component / length for component in vector]


def _fallback_embedding(text: str) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8", errors="ignore")).digest()
    seed = list(digest) * ((EMBEDDING_DIMENSION // len(digest)) + 1)
    vector = [((value / 255.0) * 2.0) - 1.0 for value in seed[:EMBEDDING_DIMENSION]]
    return _norm(vector)


def fallback_embedding(text: str, max_chars: int = MAX_EMBEDDING_CHARS) -> list[float]:
    truncated = (text or "")[:max_chars]
    return _fallback_embedding(truncated)


def _load_model() -> Any | None:
    global _MODEL, _MODEL_NAME
    if _MODEL is not None:
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL

        provider = os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower()
        model_name = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2").strip()

        if provider in {"none", "fallback", "hash"}:
            _MODEL = None
            _MODEL_NAME = "fallback-hash"
            logger.info("Embeddings provider disabled (EMBEDDING_PROVIDER=%s), using fallback embeddings", provider)
            return None

        if not model_name:
            _MODEL = None
            _MODEL_NAME = "fallback-hash"
            logger.info("EMBEDDING_MODEL is empty, using fallback embeddings")
            return None

        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except Exception:
            logger.info("sentence-transformers unavailable, using fallback embeddings")
            _MODEL = None
            _MODEL_NAME = "fallback-hash"
            return None

        try:
            _MODEL = SentenceTransformer(model_name)
            _MODEL_NAME = model_name
            logger.info("Embedding model loaded: %s", model_name)
            return _MODEL
        except Exception as exc:  # noqa: BLE001
            logger.warning("Embedding model load failed (%s), using fallback embeddings", exc)
            _MODEL = None
            _MODEL_NAME = "fallback-hash"
            return None


def embedding_model_name() -> str:
    if _MODEL_NAME:
        return _MODEL_NAME
    provider = os.getenv("EMBEDDING_PROVIDER", "auto").strip().lower()
    if provider in {"none", "fallback", "hash"}:
        return "fallback-hash"
    return os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2").strip() or "fallback-hash"


def compute_embedding(text: str, max_chars: int = MAX_EMBEDDING_CHARS) -> list[float]:
    truncated = (text or "")[:max_chars]
    model = _load_model()
    if model is None:
        return _fallback_embedding(truncated)

    try:
        vector = model.encode(truncated, normalize_embeddings=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Embedding encode failed (%s), using fallback embeddings", exc)
        return _fallback_embedding(truncated)

    values = vector.tolist() if hasattr(vector, "tolist") else list(vector)
    if not values:
        return [0.0] * EMBEDDING_DIMENSION
    if len(values) != EMBEDDING_DIMENSION:
        values = values[:EMBEDDING_DIMENSION]
        if len(values) < EMBEDDING_DIMENSION:
            values.extend([0.0] * (EMBEDDING_DIMENSION - len(values)))
    return [float(value) for value in values]


def compute_similarity(text_a: str, text_b: str) -> float:
    truncated_a = (text_a or "")[:MAX_EMBEDDING_CHARS]
    truncated_b = (text_b or "")[:MAX_EMBEDDING_CHARS]
    model = _load_model()

    if model is not None:
        # Batch-encode both texts in a single inference call for 2x throughput.
        try:
            vectors = model.encode([truncated_a, truncated_b], normalize_embeddings=True)
            embedding_a = vectors[0].tolist() if hasattr(vectors[0], "tolist") else list(vectors[0])
            embedding_b = vectors[1].tolist() if hasattr(vectors[1], "tolist") else list(vectors[1])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Batch embedding encode failed (%s), using fallback", exc)
            embedding_a = _fallback_embedding(truncated_a)
            embedding_b = _fallback_embedding(truncated_b)
    else:
        embedding_a = _fallback_embedding(truncated_a)
        embedding_b = _fallback_embedding(truncated_b)

    dot = sum(left * right for left, right in zip(embedding_a, embedding_b))
    clipped = max(-1.0, min(1.0, dot))
    normalized = (clipped + 1.0) / 2.0
    return round(max(0.0, min(1.0, normalized)), 4)
