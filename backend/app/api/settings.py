"""Settings, health and maintenance endpoints. No secret ever leaves the backend."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import __version__
from app.services.embeddings import embedding_status
from app.config import SUPPORTED_EXTENSIONS, get_settings
from app.database import repository as repo
from app.models.schemas import SettingsUpdate
from app.services import runtime_settings
from app.services.llm_service import llm_status
from app.services.vector_store import get_vector_store
from app.utils.files import FileValidationError, safe_join

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["settings"])


class ConfirmBody(BaseModel):
    confirm: bool = False


def _settings_payload() -> dict:
    s = get_settings()
    cfg = runtime_settings.get_runtime_config()
    return {
        "llm": llm_status(s),
        "embedding": {"provider": s.embedding_provider, "model": s.embedding_model if s.embedding_provider != "hashing" else "hashing (test mode)"},
        "retrieval": {
            "top_k": cfg.top_k, "similarity_threshold": cfg.similarity_threshold,
            "chunk_size": cfg.chunk_size, "chunk_overlap": cfg.chunk_overlap,
        },
        "retrieval_limits": {k: {"min": v[1], "max": v[2]} for k, v in runtime_settings.LIMITS.items()},
        "app": {
            "name": "NOVA Knowledge Studio", "version": __version__,
            "supported_types": sorted(SUPPORTED_EXTENSIONS), "max_upload_mb": s.max_upload_mb,
            "data_dir": str(s.data_dir),
        },
    }


@router.get("/health")
def health():
    s = get_settings()
    status = llm_status(s)
    emb = embedding_status()
    return {
        "status": "ok", "version": __version__,
        "llm_configured": status["configured"], "llm_provider": status["provider"],
        "embedding_provider": s.embedding_provider,
        "embedding_ready": emb["ready"], "embedding_error": emb["error"],
        "documents": len(repo.all_document_ids()), "chunks": get_vector_store().count(),
    }


@router.get("/settings")
def get_settings_endpoint():
    return _settings_payload()


@router.put("/settings")
def update_settings(body: SettingsUpdate):
    changes = body.model_dump(exclude_none=True)
    try:
        runtime_settings.save_update(changes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return _settings_payload()


@router.post("/settings/reset-retrieval")
def reset_retrieval():
    runtime_settings.reset_overrides()
    return _settings_payload()


@router.post("/settings/clear-chats")
def clear_chats(body: ConfirmBody):
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required.")
    removed = repo.delete_all_conversations()
    repo.log_activity("cleared", f"Cleared {removed} conversation(s)")
    return {"removed": removed}


@router.post("/settings/clear-knowledge")
def clear_knowledge(body: ConfirmBody):
    """Delete every document, its stored file and all vectors. Collections and chats are kept."""
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Confirmation required.")
    uploads = get_settings().uploads_dir
    docs = repo.list_documents()
    get_vector_store().reset()
    for d in docs:
        repo.delete_document(d["id"])
        try:
            path = safe_join(uploads, d["stored_name"])
            if path.exists():
                path.unlink()
        except (OSError, FileValidationError):
            logger.warning("Could not remove %s", d["stored_name"])
    repo.log_activity("cleared", f"Cleared knowledge base ({len(docs)} document(s))")
    return {"removed": len(docs)}
