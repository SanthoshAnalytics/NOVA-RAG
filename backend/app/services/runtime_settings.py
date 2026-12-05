"""Retrieval / chunking settings that can be changed from the Settings page.

Defaults come from environment variables; user overrides are stored in SQLite.
Provider, model, base URL and API keys are deliberately NOT editable here: they live in
environment variables so secrets never pass through the browser.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config import get_settings
from app.database import repository as repo

# key -> (type, minimum, maximum)
LIMITS = {
    "top_k": (int, 1, 12),
    "similarity_threshold": (float, 0.0, 0.95),
    "chunk_size": (int, 200, 2000),
    "chunk_overlap": (int, 0, 600),
}


@dataclass(frozen=True)
class RuntimeConfig:
    top_k: int
    similarity_threshold: float
    chunk_size: int
    chunk_overlap: int
    history_messages: int


def get_runtime_config() -> RuntimeConfig:
    s = get_settings()
    stored = repo.all_settings()

    def pick(key: str, default):
        typ = LIMITS[key][0]
        try:
            return typ(stored[key]) if key in stored else default
        except (TypeError, ValueError):
            return default

    cfg = RuntimeConfig(
        top_k=pick("top_k", s.top_k),
        similarity_threshold=pick("similarity_threshold", s.similarity_threshold),
        chunk_size=pick("chunk_size", s.chunk_size),
        chunk_overlap=pick("chunk_overlap", s.chunk_overlap),
        history_messages=s.history_messages,
    )
    return cfg


def validate_update(changes: dict) -> dict:
    """Validate and normalise a partial update. Raises ValueError with a friendly message."""
    current = get_runtime_config()
    clean: dict = {}
    for key, value in changes.items():
        if key not in LIMITS:
            raise ValueError(f"Unknown setting '{key}'.")
        typ, lo, hi = LIMITS[key]
        try:
            value = typ(value)
        except (TypeError, ValueError):
            raise ValueError(f"'{key}' must be a number.") from None
        if not lo <= value <= hi:
            raise ValueError(f"'{key}' must be between {lo} and {hi}.")
        clean[key] = value
    size = clean.get("chunk_size", current.chunk_size)
    overlap = clean.get("chunk_overlap", current.chunk_overlap)
    if overlap >= size:
        raise ValueError("Chunk overlap must be smaller than the chunk size.")
    return clean


def save_update(changes: dict) -> RuntimeConfig:
    clean = validate_update(changes)
    for k, v in clean.items():
        repo.set_setting(k, str(v))
    return get_runtime_config()


def reset_overrides() -> RuntimeConfig:
    for key in LIMITS:
        repo.set_setting(key, "")  # blank = fall back to default
    # blank values fail typ() conversion in pick() and therefore use defaults
    return get_runtime_config()
