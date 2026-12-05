"""Document ingestion orchestrator: extract -> clean -> chunk -> embed -> store -> mark indexed."""
from __future__ import annotations

import logging
import threading

from app.config import get_settings
from app.database import repository as repo
from app.database.db import now_iso
from app.services.document_processor import ExtractionError, process_file
from app.services.embeddings import EmbeddingError, get_embedder
from app.services.runtime_settings import get_runtime_config
from app.services.vector_store import get_vector_store
from app.utils.files import safe_join

logger = logging.getLogger(__name__)

# Embedding is CPU-heavy; processing one document at a time keeps a laptop responsive.
_processing_lock = threading.Lock()


def _fail(doc_id: str, name: str, message: str) -> None:
    try:
        get_vector_store().delete_document(doc_id)  # never leave partial vectors behind
    except Exception:  # noqa: BLE001
        logger.warning("Could not clean partial vectors for %s", doc_id)
    repo.update_document(doc_id, status="failed", error=message, chunk_count=0)
    repo.log_activity("failed", f"{name}: {message}")


def process_document(doc_id: str) -> None:
    """Run the whole ingestion pipeline for one document. Safe to call again (reprocess)."""
    with _processing_lock:
        doc = repo.get_document(doc_id)
        if doc is None:  # deleted while queued
            return
        name = doc["name"]
        repo.update_document(doc_id, status="processing", error=None)
        try:
            settings = get_settings()
            cfg = get_runtime_config()
            path = safe_join(settings.uploads_dir, doc["stored_name"])
            if not path.exists():
                raise ExtractionError("The stored file is missing from disk. Please upload it again.")

            chunks, page_count, outline, char_count = process_file(
                path, doc["ext"], cfg.chunk_size, cfg.chunk_overlap
            )
            embedder = get_embedder()
            texts_for_embedding = [
                f"{name}" + (f" - {c.section}" if c.section else "") + f"\n{c.text}" for c in chunks
            ]
            vectors = embedder.embed_documents(texts_for_embedding)

            store = get_vector_store()
            store.delete_document(doc_id)  # idempotent: clears older chunks when reprocessing
            store.add_chunks(
                ids=[f"{doc_id}:{c.index}" for c in chunks],
                embeddings=vectors,
                texts=[c.text for c in chunks],
                metadatas=[
                    {
                        "document_id": doc_id,
                        "document_name": name,
                        "chunk_index": c.index,
                        "page": c.page or 0,
                        "section": c.section or "",
                        "collection_id": doc["collection_id"] or "",
                    }
                    for c in chunks
                ],
            )
            # The document may have been deleted while we were embedding.
            if repo.get_document(doc_id) is None:
                store.delete_document(doc_id)
                return
            repo.update_document(
                doc_id, status="indexed", error=None, chunk_count=len(chunks), page_count=page_count,
                char_count=char_count, outline=outline, indexed_at=now_iso(),
            )
            repo.log_activity("indexed", f"{name} ({len(chunks)} chunks)")
        except (ExtractionError, EmbeddingError) as exc:
            _fail(doc_id, name, str(exc))
        except Exception:  # noqa: BLE001 - never leak internals to the UI
            logger.exception("Unexpected failure while processing document %s", doc_id)
            _fail(doc_id, name, "Unexpected error while processing this document. Check the server log for details.")
