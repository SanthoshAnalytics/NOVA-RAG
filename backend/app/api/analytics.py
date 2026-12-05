"""Analytics + Knowledge Atlas data. Everything is computed from real stored data."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
from fastapi import APIRouter, Query

from app.database import repository as repo
from app.services.vector_store import get_vector_store

router = APIRouter(prefix="/api", tags=["analytics"])


@router.get("/analytics")
def analytics():
    counts = repo.analytics_counts()
    outcomes = repo.processing_outcomes()
    finished = outcomes["indexed"] + outcomes["failed"]
    per_day = {r["day"]: r["n"] for r in repo.questions_per_day(14)}
    today = date.today()
    series = []
    for offset in range(13, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        series.append({"day": day, "questions": per_day.get(day, 0)})
    return {
        **counts,
        "processing_success_rate": round(outcomes["indexed"] / finished, 4) if finished else None,
        "processing_outcomes": outcomes,
        "top_documents": repo.top_referenced_documents(8),
        "questions_per_day": series,
        "recent_activity": repo.recent_activity(12),
    }


@router.get("/atlas")
def atlas(min_similarity: float = Query(default=0.5, ge=0.0, le=0.99), neighbours: int = Query(default=3, ge=1, le=6)):
    """Nodes = documents. Edges are of two real kinds:
    * `similar`  - cosine similarity between the mean chunk embeddings of two documents
    * `co_cited` - the two documents were cited together in the same answer
    """
    documents = repo.list_documents()
    doc_ids = {d["id"] for d in documents}

    # documents used by the most recent answer that had sources (cited ones, else retrieved ones)
    latest = repo.latest_assistant_sources()
    cited_ids = {s["document_id"] for s in latest if s.get("cited")}
    used = cited_ids or {s["document_id"] for s in latest}

    centroids = {k: v for k, v in get_vector_store().document_centroids().items() if k in doc_ids}
    ids = list(centroids)
    similar: dict[tuple[str, str], float] = {}
    if len(ids) > 1:
        matrix = np.vstack([centroids[i] for i in ids])
        sims = matrix @ matrix.T
        for row, a in enumerate(ids):
            order = np.argsort(-sims[row])
            picked = 0
            for col in order:
                b = ids[col]
                if b == a:
                    continue
                score = float(sims[row][col])
                if score < min_similarity or picked >= neighbours:
                    break
                similar[tuple(sorted((a, b)))] = round(score, 4)  # type: ignore[index]
                picked += 1

    edges = [
        {"source": a, "target": b, "kind": "similar", "weight": w} for (a, b), w in similar.items()
    ] + [
        {"source": e["source"], "target": e["target"], "kind": "co_cited", "weight": e["weight"]}
        for e in repo.co_citation_edges() if e["source"] in doc_ids and e["target"] in doc_ids
    ]
    return {
        "nodes": [
            {
                "id": d["id"], "name": d["name"], "status": d["status"], "ext": d["ext"],
                "collection_id": d["collection_id"], "collection_name": d["collection_name"],
                "chunk_count": d["chunk_count"], "page_count": d["page_count"],
                "size_bytes": d["size_bytes"], "created_at": d["created_at"],
                "used_in_latest_answer": d["id"] in used,
            }
            for d in documents
        ],
        "edges": edges,
        "collections": repo.list_collections(),
        "min_similarity": min_similarity,
    }
