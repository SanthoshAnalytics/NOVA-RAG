"""Embedding providers.

* `sentence-transformers` (default): a real local semantic model, runs on CPU.
  The model is downloaded once from Hugging Face on first use, then cached on disk.
* `hashing`: a tiny deterministic bag-of-words embedder with no downloads. It exists so
  the automated tests (and offline demos) can run anywhere. It matches on shared words
  rather than meaning, so use sentence-transformers for real work.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from functools import lru_cache
from typing import Protocol

from app.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    """User-facing embedding failure."""


class Embedder(Protocol):
    signature: str  # changes whenever vectors from this embedder become incompatible

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str) -> None:
        self.model_name = model_name
        self.signature = f"st::{model_name}"
        self._model = None
        self._lock = threading.Lock()
        self._query_cache: dict[str, list[float]] = {}  # repeated / retried questions skip re-encoding

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from sentence_transformers import SentenceTransformer

                    logger.info("Loading embedding model %s (first run downloads it)...", self.model_name)
                    self._model = SentenceTransformer(self.model_name, device="cpu")
                except Exception as exc:  # noqa: BLE001
                    logger.error("Embedding model load failed: %s", type(exc).__name__)
                    raise EmbeddingError(
                        f"Could not load the embedding model '{self.model_name}'. On the first run NOVA "
                        "downloads it from Hugging Face, so check your internet connection and the model name."
                    ) from None
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load()
        vecs = model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        cached = self._query_cache.get(text)
        if cached is None:
            cached = self.embed_documents([text])[0]
            if len(self._query_cache) >= 256:
                self._query_cache.pop(next(iter(self._query_cache)))
            self._query_cache[text] = cached
        return cached


_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    "a an and are as at be by for from has have how i in is it its of on or that the this to was "
    "what when where which who why will with you your do does can should".split()
)


class HashingEmbedder:
    """Deterministic feature-hashing embedder (unigrams + bigrams, L2 normalised)."""

    def __init__(self, dim: int = 768) -> None:
        self.dim = dim
        self.signature = f"hashing::{dim}"

    @staticmethod
    def _fold(token: str) -> str:
        """Treat simple plurals as the same word ("permits" == "permit")."""
        return token[:-1] if len(token) > 3 and token.endswith("s") and not token.endswith("ss") else token

    def _embed(self, text: str) -> list[float]:
        tokens = [self._fold(t) for t in _TOKEN.findall(text.lower()) if t not in _STOPWORDS]
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        vec = [0.0] * self.dim
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            vec[h % self.dim] += 1.0
        # sublinear term frequency, then L2-normalise
        vec = [math.log1p(v) for v in vec]
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    if s.embedding_provider == "hashing":
        return HashingEmbedder()
    if s.embedding_provider == "sentence-transformers":
        return SentenceTransformerEmbedder(s.embedding_model)
    raise EmbeddingError(
        f"Unknown NOVA_EMBEDDING_PROVIDER '{s.embedding_provider}'. Use 'sentence-transformers' or 'hashing'."
    )


# ---------------------------------------------------------------- warm-up / status
_warm: dict = {"started": False, "error": None}


def start_warmup() -> None:
    """Load the embedding model in the background at startup.

    The first run downloads ~90 MB. Doing it here (instead of during the user's first upload or
    question) means the download happens once, with progress visible in the server log, and the
    app can tell the user what is going on through /api/health.
    """
    if _warm["started"]:
        return
    _warm["started"] = True

    def work() -> None:
        try:
            get_embedder().embed_query("warm up")
            logger.info("Embedding model is ready.")
        except Exception as exc:  # noqa: BLE001
            _warm["error"] = str(exc)
            logger.error("Embedding warm-up failed: %s", exc)

    threading.Thread(target=work, daemon=True, name="embedding-warmup").start()


def embedding_status() -> dict:
    """{'ready': bool, 'error': str | None} - safe to call at any time, never loads the model."""
    emb = get_embedder()
    ready = bool(getattr(emb, "is_loaded", True))
    return {"ready": ready, "error": None if ready else _warm["error"]}
