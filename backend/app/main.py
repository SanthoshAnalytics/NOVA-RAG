"""NOVA backend entry point.

Run from the `backend` folder:  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import analytics, chat, collections, documents, settings as settings_api
from app.config import get_settings
from app.database import repository as repo
from app.database.db import init_db
from app.services.embeddings import get_embedder, start_warmup
from app.services.vector_store import get_vector_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nova")


def reconcile_startup_state() -> None:
    """Make sure SQLite, the vector store and the embedding model agree after a restart."""
    store = get_vector_store()

    # 1. documents that were mid-processing when the server stopped cannot be trusted
    for doc in repo.stuck_documents():
        store.delete_document(doc["id"])
        repo.update_document(
            doc["id"], status="failed", chunk_count=0,
            error="Processing was interrupted by a restart. Press Retry to process it again.",
        )

    # 2. vectors from a different embedding model are not comparable with new queries
    signature = get_embedder().signature
    previous = repo.get_setting("embedding_signature")
    if previous is not None and previous != signature:
        indexed = repo.indexed_documents()
        if indexed:
            logger.warning("Embedding model changed; marking %d document(s) for re-indexing", len(indexed))
            store.reset()
            for doc in indexed:
                repo.update_document(
                    doc["id"], status="failed", chunk_count=0,
                    error="The embedding model changed, so this document must be re-indexed. Press Retry.",
                )
    repo.set_setting("embedding_signature", signature)

    # 3. remove vector records whose document no longer exists in SQLite
    orphans = store.document_ids() - repo.all_document_ids()
    for doc_id in orphans:
        store.delete_document(doc_id)
    if orphans:
        logger.info("Removed vectors for %d orphaned document(s)", len(orphans))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    try:
        reconcile_startup_state()
    except Exception:  # noqa: BLE001 - the app should still start so the user can see errors in the UI
        logger.exception("Startup reconciliation failed")
    logger.info("NOVA backend ready (data dir: %s)", get_settings().data_dir)
    start_warmup()
    yield


app = FastAPI(title="NOVA Knowledge Studio API", version=__version__, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(p) for p in first.get("loc", []) if p not in ("body", "query", "path"))
    message = first.get("msg", "Invalid request.").removeprefix("Value error, ")
    return JSONResponse(status_code=422, content={"detail": f"{field}: {message}" if field else message})


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server. Check the backend log."})


for module in (documents, chat, collections, analytics, settings_api):
    app.include_router(module.router)
