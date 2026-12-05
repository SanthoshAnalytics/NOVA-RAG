"""ChromaDB wrapper. One persistent collection holds every chunk of every document.

Chroma metadata values may not be None, so "no page" is stored as 0 and "no collection"
as an empty string.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings

from app.config import get_settings

logger = logging.getLogger(__name__)

COLLECTION_NAME = "nova_chunks"
_BATCH = 256


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    document_name: str
    page: int | None
    section: str | None
    collection_id: str | None
    text: str
    score: float  # cosine similarity in [-1, 1]; higher is more similar


class VectorStore:
    def __init__(self) -> None:
        s = get_settings()
        self._client = chromadb.PersistentClient(
            path=str(s.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._lock = threading.RLock()
        self._collection = self._open()
        self.version = 0  # bumped on every write so keyword indexes know when to rebuild

    def _open(self):
        return self._client.get_or_create_collection(
            name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"}
        )

    # -- writes --------------------------------------------------------------
    def add_chunks(
        self, *, ids: list[str], embeddings: list[list[float]], texts: list[str], metadatas: list[dict[str, Any]]
    ) -> None:
        with self._lock:
            self.version += 1
            for i in range(0, len(ids), _BATCH):
                sl = slice(i, i + _BATCH)
                self._collection.add(
                    ids=ids[sl], embeddings=embeddings[sl], documents=texts[sl], metadatas=metadatas[sl]
                )

    def delete_document(self, document_id: str) -> None:
        with self._lock:
            self.version += 1
            self._collection.delete(where={"document_id": document_id})

    def set_document_collection(self, document_id: str, collection_id: str | None) -> None:
        with self._lock:
            self.version += 1
            got = self._collection.get(where={"document_id": document_id}, include=["metadatas"])
            ids, metas = got["ids"], got["metadatas"] or []
            if not ids:
                return
            new = [{**m, "collection_id": collection_id or ""} for m in metas]
            self._collection.update(ids=ids, metadatas=new)

    def rename_document(self, document_id: str, name: str) -> None:
        with self._lock:
            self.version += 1
            got = self._collection.get(where={"document_id": document_id}, include=["metadatas"])
            ids, metas = got["ids"], got["metadatas"] or []
            if not ids:
                return
            self._collection.update(ids=ids, metadatas=[{**m, "document_name": name} for m in metas])

    def reset(self) -> None:
        with self._lock:
            self.version += 1
            try:
                self._client.delete_collection(COLLECTION_NAME)
            except Exception:  # noqa: BLE001 - collection may not exist
                pass
            self._collection = self._open()

    # -- reads ---------------------------------------------------------------
    def count(self) -> int:
        with self._lock:
            return self._collection.count()

    def count_for_document(self, document_id: str) -> int:
        with self._lock:
            return len(self._collection.get(where={"document_id": document_id}, include=[])["ids"])

    def query(self, embedding: list[float], top_k: int, collection_id: str | None = None) -> list[Hit]:
        with self._lock:
            total = self._collection.count()
            if total == 0:
                return []
            where = {"collection_id": collection_id} if collection_id else None
            res = self._collection.query(
                query_embeddings=[embedding],
                n_results=min(top_k, total),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        hits: list[Hit] = []
        for cid, text, meta, dist in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]
        ):
            page = int(meta.get("page", 0) or 0)
            hits.append(
                Hit(
                    chunk_id=cid,
                    document_id=meta["document_id"],
                    document_name=meta.get("document_name", ""),
                    page=page or None,
                    section=meta.get("section") or None,
                    collection_id=meta.get("collection_id") or None,
                    text=text,
                    score=round(1.0 - float(dist), 4),  # chroma cosine distance = 1 - cosine similarity
                )
            )
        return hits

    def all_chunks(self) -> list[Hit]:
        """Every stored chunk (score 0). Feeds the keyword (BM25) index; cheap for personal-sized libraries."""
        out: list[Hit] = []
        offset = 0
        with self._lock:
            while True:
                got = self._collection.get(include=["documents", "metadatas"], limit=1000, offset=offset)
                ids = got["ids"] or []
                if not ids:
                    break
                for cid, text, meta in zip(ids, got["documents"], got["metadatas"]):
                    page = int(meta.get("page", 0) or 0)
                    out.append(Hit(chunk_id=cid, document_id=meta["document_id"],
                                   document_name=meta.get("document_name", ""), page=page or None,
                                   section=meta.get("section") or None,
                                   collection_id=meta.get("collection_id") or None, text=text, score=0.0))
                offset += len(ids)
        return out

    def document_ids(self) -> set[str]:
        ids: set[str] = set()
        offset = 0
        with self._lock:
            while True:
                got = self._collection.get(include=["metadatas"], limit=1000, offset=offset)
                metas = got["metadatas"] or []
                if not metas:
                    break
                ids.update(m["document_id"] for m in metas)
                offset += len(metas)
        return ids

    def document_centroids(self) -> dict[str, np.ndarray]:
        """Mean chunk embedding per document (unit length). Used for the Knowledge Atlas."""
        sums: dict[str, np.ndarray] = {}
        counts: dict[str, int] = {}
        offset = 0
        with self._lock:
            while True:
                got = self._collection.get(include=["metadatas", "embeddings"], limit=500, offset=offset)
                metas = got["metadatas"] or []
                if not metas:
                    break
                embs = np.asarray(got["embeddings"], dtype=np.float32)
                for meta, emb in zip(metas, embs):
                    did = meta["document_id"]
                    sums[did] = sums.get(did, 0) + emb
                    counts[did] = counts.get(did, 0) + 1
                offset += len(metas)
        out: dict[str, np.ndarray] = {}
        for did, total in sums.items():
            mean = total / counts[did]
            norm = np.linalg.norm(mean)
            if norm > 0:
                out[did] = mean / norm
        return out


@lru_cache
def get_vector_store() -> VectorStore:
    return VectorStore()
