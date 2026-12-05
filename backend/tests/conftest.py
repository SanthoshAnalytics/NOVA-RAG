"""Test configuration.

Tests run against a throw-away data directory with the offline `hashing` embedder and the
`extractive` (no-LLM) answer mode, so they need no internet, no GPU and no API key.
Environment variables are set BEFORE the app is imported because settings are cached.
"""
import os
import shutil
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="nova-tests-")
os.environ.update(
    {
        "NOVA_DATA_DIR": _TMP,
        "NOVA_EMBEDDING_PROVIDER": "hashing",
        "NOVA_LLM_PROVIDER": "extractive",
        "NOVA_LLM_API_KEY": "",
        "NOVA_SIMILARITY_THRESHOLD": "0.12",
        "NOVA_TOP_K": "4",
        "NOVA_CHUNK_SIZE": "800",
        "NOVA_CHUNK_OVERLAP": "120",
        "NOVA_MAX_UPLOAD_MB": "25",
    }
)
os.environ.pop("OPENAI_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def _app_client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(_app_client):
    """A TestClient with an empty knowledge base and empty chat history."""
    wipe()
    yield _app_client


def wipe() -> None:
    from app.config import get_settings
    from app.database.db import connect
    from app.services.vector_store import get_vector_store

    get_vector_store().reset()
    with connect() as c:
        for table in ("source_refs", "messages", "conversations", "documents", "collections", "activity", "app_settings"):
            c.execute(f"DELETE FROM {table}")
    for f in get_settings().uploads_dir.glob("*"):
        f.unlink()


@pytest.fixture()
def handbook_bytes() -> bytes:
    return (SAMPLES / "sample_college_handbook.md").read_bytes()


@pytest.fixture()
def pdf_bytes() -> bytes:
    return (SAMPLES / "sample_product_docs.pdf").read_bytes()
