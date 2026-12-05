from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException

from app.database import repository as repo
from app.models.schemas import CollectionIn, CollectionOut
from app.services.vector_store import get_vector_store

router = APIRouter(prefix="/api/collections", tags=["collections"])


@router.get("", response_model=list[CollectionOut])
def list_collections():
    return repo.list_collections()


@router.post("", response_model=CollectionOut, status_code=201)
def create_collection(body: CollectionIn):
    try:
        created = repo.create_collection(body.name, body.color)
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="A collection with that name already exists.") from None
    repo.log_activity("collection", f"Created collection {body.name}")
    return created


@router.delete("/{collection_id}", status_code=204)
def delete_collection(collection_id: str):
    """Deletes the collection only. Its documents are kept and become unassigned."""
    collection = repo.get_collection(collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found.")
    store = get_vector_store()
    for doc in repo.list_documents(collection_id=collection_id):
        store.set_document_collection(doc["id"], None)
    repo.delete_collection(collection_id)
    repo.log_activity("collection", f"Deleted collection {collection['name']}")
