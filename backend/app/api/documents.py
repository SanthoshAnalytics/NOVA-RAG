"""Document endpoints: upload, list, rename/move, delete, reprocess, preview."""
from __future__ import annotations

import logging
import os
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.config import get_settings
from app.database import repository as repo
from app.database.db import new_id
from app.models.schemas import DocumentOut, DocumentUpdate
from app.services.ingestion import process_document
from app.services.vector_store import get_vector_store
from app.utils.files import (
    FileValidationError, clean_display_name, safe_join, sha256_of, validate_content, validate_extension,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["documents"])

_READ_BLOCK = 1024 * 1024
MEDIA_TYPES = {".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}


def _out(doc: dict) -> DocumentOut:
    return DocumentOut(**doc)


def _require(doc_id: str) -> dict:
    doc = repo.get_document(doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return doc


def _remove_file(stored_name: str) -> None:
    try:
        path = safe_join(get_settings().uploads_dir, stored_name)
        if path.exists():
            path.unlink()
    except (OSError, FileValidationError):
        logger.warning("Could not remove stored file %s", stored_name)


@router.post("/upload", status_code=202, response_model=DocumentOut)
async def upload_document(
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
    collection_id: Annotated[str | None, Form()] = None,
):
    settings = get_settings()
    original = file.filename or "untitled"
    try:
        ext = validate_extension(original)
    except FileValidationError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from None

    if collection_id and repo.get_collection(collection_id) is None:
        raise HTTPException(status_code=404, detail="That collection does not exist.")

    doc_id = new_id()
    stored_name = f"{doc_id}{ext}"
    dest = safe_join(settings.uploads_dir, stored_name)

    # Stream to disk with a hard size limit so a huge upload cannot exhaust memory/disk.
    size = 0
    try:
        with dest.open("wb") as out:
            while block := await file.read(_READ_BLOCK):
                size += len(block)
                if size > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=413, detail=f"File is too large. The limit is {settings.max_upload_mb} MB."
                    )
                out.write(block)
        validate_content(dest, ext)
        digest = sha256_of(dest)
    except FileValidationError as exc:
        _discard(dest)
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except HTTPException:
        _discard(dest)
        raise
    except OSError:
        _discard(dest)
        raise HTTPException(status_code=500, detail="Could not save the uploaded file.") from None

    existing = repo.find_document_by_hash(digest)
    if existing is not None:
        _discard(dest)
        return JSONResponse(
            status_code=409,
            content={"detail": f"This file was already uploaded as “{existing['name']}”.",
                     "document": DocumentOut(**existing).model_dump()},
        )

    doc = repo.insert_document(
        doc_id=doc_id, name=clean_display_name(original), original_filename=clean_display_name(original),
        ext=ext, stored_name=stored_name, size_bytes=size, sha256=digest, status="processing",
        collection_id=collection_id or None,
    )
    repo.log_activity("upload", doc["name"])
    background.add_task(process_document, doc_id)
    return _out(doc)


def _discard(path) -> None:
    try:
        if os.path.exists(path):
            os.unlink(path)
    except OSError:
        pass


@router.get("", response_model=list[DocumentOut])
def list_documents(
    search: str | None = Query(default=None, max_length=100),
    status: str | None = Query(default=None, pattern="^(uploading|processing|indexed|failed)$"),
    ext: str | None = Query(default=None, pattern=r"^\.(pdf|txt|md)$"),
    collection_id: str | None = None,
):
    return [_out(d) for d in repo.list_documents(search=search, status=status, ext=ext, collection_id=collection_id)]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: str):
    return _out(_require(doc_id))


@router.patch("/{doc_id}", response_model=DocumentOut)
def update_document(doc_id: str, body: DocumentUpdate):
    doc = _require(doc_id)
    changes: dict = {}
    store = get_vector_store()
    if body.name is not None:
        changes["name"] = body.name
    if body.clear_collection:
        changes["collection_id"] = None
    elif body.collection_id is not None:
        if repo.get_collection(body.collection_id) is None:
            raise HTTPException(status_code=404, detail="That collection does not exist.")
        changes["collection_id"] = body.collection_id
    updated = repo.update_document(doc_id, **changes) if changes else doc
    # keep vector metadata in step with SQLite so filters and citations stay correct
    if "name" in changes:
        store.rename_document(doc_id, changes["name"])
    if "collection_id" in changes:
        store.set_document_collection(doc_id, changes["collection_id"])
    return _out(updated)  # type: ignore[arg-type]


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str):
    doc = _require(doc_id)
    # vectors first: if this fails nothing else is touched, so no orphan can be created
    get_vector_store().delete_document(doc_id)
    repo.delete_document(doc_id)
    _remove_file(doc["stored_name"])
    repo.log_activity("deleted", doc["name"])


@router.post("/{doc_id}/reprocess", status_code=202, response_model=DocumentOut)
def reprocess_document(doc_id: str, background: BackgroundTasks):
    doc = _require(doc_id)
    if doc["status"] in ("uploading", "processing"):
        raise HTTPException(status_code=409, detail="This document is already being processed.")
    updated = repo.update_document(doc_id, status="processing", error=None)
    background.add_task(process_document, doc_id)
    return _out(updated)  # type: ignore[arg-type]


@router.get("/{doc_id}/file")
def preview_file(doc_id: str):
    """Serve the original file for in-browser preview (PDF viewer or plain text)."""
    doc = _require(doc_id)
    try:
        path = safe_join(get_settings().uploads_dir, doc["stored_name"])
    except FileValidationError:
        raise HTTPException(status_code=404, detail="File not found.") from None
    if not path.exists():
        raise HTTPException(status_code=404, detail="The stored file is missing from disk.")
    if doc["ext"] == ".docx":  # browsers cannot show Word files: preview the extracted text instead
        from fastapi.responses import PlainTextResponse
        from app.services.document_processor import ExtractionError, docx_to_markdown

        try:
            return PlainTextResponse(docx_to_markdown(path), headers={"X-Content-Type-Options": "nosniff"})
        except ExtractionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
    return FileResponse(
        path, media_type=MEDIA_TYPES.get(doc["ext"], "application/octet-stream"),
        # Text is always served as text/plain and nosniff stops browsers from treating it as HTML.
        headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"},
    )
