"""Safe file handling helpers (validation, naming, path-traversal protection)."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

from app.config import SUPPORTED_EXTENSIONS


class FileValidationError(ValueError):
    """Raised when an uploaded file is not acceptable. Message is safe to show to users."""


def clean_display_name(filename: str) -> str:
    """Return a harmless, human-friendly document name derived from an upload filename."""
    name = Path(filename.replace("\\", "/")).name  # drop any directory components
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return name[:200] or "untitled"


def get_extension(filename: str) -> str:
    ext = Path(clean_display_name(filename)).suffix.lower()
    if ext == ".markdown":
        ext = ".md"
    return ext


def validate_extension(filename: str) -> str:
    ext = get_extension(filename)
    if ext not in SUPPORTED_EXTENSIONS and ext != ".md":
        raise FileValidationError(
            "Unsupported file type. NOVA accepts PDF (.pdf), Word (.docx), plain text (.txt) and Markdown (.md) files."
        )
    return ext


def validate_content(path: Path, ext: str) -> None:
    """Cheap content sniffing so that a renamed binary cannot masquerade as a document."""
    size = path.stat().st_size
    if size == 0:
        raise FileValidationError("The file is empty.")
    with path.open("rb") as fh:
        head = fh.read(4096)
    if ext == ".pdf":
        if b"%PDF-" not in head[:1024]:
            raise FileValidationError("This file has a .pdf extension but is not a valid PDF.")
    elif ext == ".docx":
        if not head.startswith(b"PK"):
            raise FileValidationError("This file has a .docx extension but is not a valid Word document (older .doc files are not supported).")
    else:
        if b"\x00" in head:
            raise FileValidationError("This file looks binary, not text. Please upload a real .txt or .md file.")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe_join(base: Path, name: str) -> Path:
    """Join `name` onto `base`, refusing anything that escapes `base`."""
    base_resolved = base.resolve()
    candidate = (base_resolved / name).resolve()
    if base_resolved != candidate and base_resolved not in candidate.parents:
        raise FileValidationError("Invalid file path.")
    return candidate
