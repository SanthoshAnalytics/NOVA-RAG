"""All SQL lives here so API routes and services stay free of query strings."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.database.db import connect, new_id, now_iso


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


# --------------------------------------------------------------------------- #
# activity
# --------------------------------------------------------------------------- #
def log_activity(kind: str, detail: str) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO activity (kind, detail, created_at) VALUES (?,?,?)",
            (kind, detail[:300], now_iso()),
        )


def recent_activity(limit: int = 12) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT kind, detail, created_at FROM activity ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# app settings (key/value)
# --------------------------------------------------------------------------- #
def get_setting(key: str) -> str | None:
    with connect() as c:
        row = c.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO app_settings (key,value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def all_settings() -> dict[str, str]:
    with connect() as c:
        rows = c.execute("SELECT key, value FROM app_settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


# --------------------------------------------------------------------------- #
# collections
# --------------------------------------------------------------------------- #
def create_collection(name: str, color: str) -> dict:
    cid = new_id()
    with connect() as c:
        c.execute(
            "INSERT INTO collections (id,name,color,created_at) VALUES (?,?,?,?)",
            (cid, name, color, now_iso()),
        )
    return get_collection(cid)  # type: ignore[return-value]


def get_collection(cid: str) -> dict | None:
    with connect() as c:
        row = c.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM documents d WHERE d.collection_id=c.id) AS document_count "
            "FROM collections c WHERE c.id=?",
            (cid,),
        ).fetchone()
    return _row(row)


def list_collections() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM documents d WHERE d.collection_id=c.id) AS document_count "
            "FROM collections c ORDER BY c.name COLLATE NOCASE"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_collection(cid: str) -> bool:
    with connect() as c:
        cur = c.execute("DELETE FROM collections WHERE id=?", (cid,))
    return cur.rowcount > 0


# --------------------------------------------------------------------------- #
# documents
# --------------------------------------------------------------------------- #
def insert_document(
    *, doc_id: str, name: str, original_filename: str, ext: str, stored_name: str,
    size_bytes: int, sha256: str, status: str, collection_id: str | None,
) -> dict:
    ts = now_iso()
    with connect() as c:
        c.execute(
            "INSERT INTO documents (id,name,original_filename,ext,stored_name,size_bytes,sha256,"
            "status,collection_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (doc_id, name, original_filename, ext, stored_name, size_bytes, sha256, status,
             collection_id, ts, ts),
        )
    return get_document(doc_id)  # type: ignore[return-value]


def _hydrate_document(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d["outline"] = json.loads(d.get("outline") or "[]")
    return d


def get_document(doc_id: str) -> dict | None:
    with connect() as c:
        row = c.execute(
            "SELECT d.*, c.name AS collection_name FROM documents d "
            "LEFT JOIN collections c ON c.id=d.collection_id WHERE d.id=?",
            (doc_id,),
        ).fetchone()
    return _hydrate_document(row)


def find_document_by_hash(sha256: str) -> dict | None:
    with connect() as c:
        row = c.execute(
            "SELECT d.*, c.name AS collection_name FROM documents d "
            "LEFT JOIN collections c ON c.id=d.collection_id WHERE d.sha256=?",
            (sha256,),
        ).fetchone()
    return _hydrate_document(row)


def list_documents(
    *, search: str | None = None, status: str | None = None,
    ext: str | None = None, collection_id: str | None = None,
) -> list[dict]:
    sql = (
        "SELECT d.*, c.name AS collection_name FROM documents d "
        "LEFT JOIN collections c ON c.id=d.collection_id WHERE 1=1"
    )
    params: list[Any] = []
    if search:
        sql += " AND (d.name LIKE ? ESCAPE '\\' OR d.original_filename LIKE ? ESCAPE '\\')"
        like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        params += [like, like]
    if status:
        sql += " AND d.status=?"
        params.append(status)
    if ext:
        sql += " AND d.ext=?"
        params.append(ext)
    if collection_id == "none":
        sql += " AND d.collection_id IS NULL"
    elif collection_id:
        sql += " AND d.collection_id=?"
        params.append(collection_id)
    sql += " ORDER BY d.created_at DESC"
    with connect() as c:
        rows = c.execute(sql, params).fetchall()
    return [_hydrate_document(r) for r in rows]  # type: ignore[misc]


_DOC_FIELDS = {
    "name", "status", "error", "collection_id", "page_count", "chunk_count",
    "char_count", "outline", "indexed_at", "size_bytes",
}


def update_document(doc_id: str, **fields: Any) -> dict | None:
    if not fields:
        return get_document(doc_id)
    bad = set(fields) - _DOC_FIELDS
    if bad:
        raise ValueError(f"Unknown document fields: {bad}")
    if "outline" in fields:
        fields["outline"] = json.dumps(fields["outline"])
    fields["updated_at"] = now_iso()
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE documents SET {cols} WHERE id=?", [*fields.values(), doc_id])
    return get_document(doc_id)


def delete_document(doc_id: str) -> bool:
    with connect() as c:
        cur = c.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    return cur.rowcount > 0


def all_document_ids() -> set[str]:
    with connect() as c:
        rows = c.execute("SELECT id FROM documents").fetchall()
    return {r["id"] for r in rows}


def stuck_documents() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT id, name FROM documents WHERE status IN ('uploading','processing')"
        ).fetchall()
    return [dict(r) for r in rows]


def indexed_documents() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT id, name FROM documents WHERE status='indexed'").fetchall()
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# conversations & messages
# --------------------------------------------------------------------------- #
def create_conversation(title: str, collection_id: str | None) -> dict:
    cid, ts = new_id(), now_iso()
    with connect() as c:
        c.execute(
            "INSERT INTO conversations (id,title,collection_id,created_at,updated_at) VALUES (?,?,?,?,?)",
            (cid, title[:80], collection_id, ts, ts),
        )
    return get_conversation_row(cid)  # type: ignore[return-value]


def get_conversation_row(cid: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
    return _row(row)


def list_conversations() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count "
            "FROM conversations c ORDER BY c.updated_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def _hydrate_message(row: sqlite3.Row) -> dict:
    d = dict(row)
    d.pop("rid", None)
    d["sources"] = json.loads(d["sources"] or "[]")
    d["followups"] = json.loads(d["followups"] or "[]")
    d["stopped"] = bool(d["stopped"])
    return d


def list_messages(conversation_id: str, limit: int | None = None) -> list[dict]:
    with connect() as c:
        if limit:
            rows = c.execute(
                "SELECT * FROM (SELECT rowid AS rid, * FROM messages WHERE conversation_id=? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?) ORDER BY created_at, rid",
                (conversation_id, limit),
            ).fetchall()
        else:
            rows = c.execute(
                "SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at, rowid",
                (conversation_id,),
            ).fetchall()
    return [_hydrate_message(r) for r in rows]


def add_message(
    conversation_id: str, role: str, content: str, *, sources: list | None = None,
    followups: list | None = None, stopped: bool = False, error: str | None = None,
) -> dict:
    mid, ts = new_id(), now_iso()
    with connect() as c:
        c.execute(
            "INSERT INTO messages (id,conversation_id,role,content,sources,followups,stopped,error,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (mid, conversation_id, role, content, json.dumps(sources or []),
             json.dumps(followups or []), int(stopped), error, ts),
        )
        c.execute("UPDATE conversations SET updated_at=? WHERE id=?", (ts, conversation_id))
        row = c.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
    return _hydrate_message(row)


def set_message_followups(message_id: str, followups: list[str]) -> None:
    with connect() as c:
        c.execute("UPDATE messages SET followups=? WHERE id=?", (json.dumps(followups), message_id))


def set_message_feedback(message_id: str, feedback: str | None) -> bool:
    with connect() as c:
        cur = c.execute(
            "UPDATE messages SET feedback=? WHERE id=? AND role='assistant'", (feedback, message_id)
        )
    return cur.rowcount > 0


def add_source_refs(message_id: str, refs: list[dict]) -> None:
    if not refs:
        return
    with connect() as c:
        c.executemany(
            "INSERT INTO source_refs (message_id,document_id,chunk_id,score,cited) VALUES (?,?,?,?,?)",
            [(message_id, r["document_id"], r["chunk_id"], r["score"], int(r["cited"])) for r in refs],
        )


def delete_conversation(cid: str) -> bool:
    with connect() as c:
        cur = c.execute("DELETE FROM conversations WHERE id=?", (cid,))
    return cur.rowcount > 0


def delete_all_conversations() -> int:
    with connect() as c:
        cur = c.execute("DELETE FROM conversations")
    return cur.rowcount


def rename_conversation(cid: str, title: str) -> bool:
    with connect() as c:
        cur = c.execute("UPDATE conversations SET title=? WHERE id=?", (title[:80], cid))
    return cur.rowcount > 0


def latest_assistant_sources() -> list[dict]:
    """Sources of the most recent answer that cited at least one document."""
    with connect() as c:
        row = c.execute(
            "SELECT sources FROM messages WHERE role='assistant' AND sources != '[]' "
            "ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
    return json.loads(row["sources"]) if row else []


# --------------------------------------------------------------------------- #
# analytics
# --------------------------------------------------------------------------- #
def analytics_counts() -> dict[str, Any]:
    with connect() as c:
        one = lambda sql: c.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "total_documents": one("SELECT COUNT(*) FROM documents"),
            "indexed_documents": one("SELECT COUNT(*) FROM documents WHERE status='indexed'"),
            "failed_documents": one("SELECT COUNT(*) FROM documents WHERE status='failed'"),
            "total_chunks": one("SELECT COALESCE(SUM(chunk_count),0) FROM documents WHERE status='indexed'"),
            "total_conversations": one("SELECT COUNT(*) FROM conversations"),
            "total_questions": one("SELECT COUNT(*) FROM messages WHERE role='user'"),
            "answers_with_citations": one(
                "SELECT COUNT(DISTINCT message_id) FROM source_refs WHERE cited=1"
            ),
            "feedback_up": one("SELECT COUNT(*) FROM messages WHERE feedback='up'"),
            "feedback_down": one("SELECT COUNT(*) FROM messages WHERE feedback='down'"),
        }


def processing_outcomes() -> dict[str, int]:
    """Lifetime processing outcomes, taken from the activity log."""
    with connect() as c:
        rows = c.execute(
            "SELECT kind, COUNT(*) AS n FROM activity WHERE kind IN ('indexed','failed') GROUP BY kind"
        ).fetchall()
    out = {r["kind"]: r["n"] for r in rows}
    return {"indexed": out.get("indexed", 0), "failed": out.get("failed", 0)}


def top_referenced_documents(limit: int = 8) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT d.id, d.name, COUNT(DISTINCT r.message_id) AS references_count "
            "FROM source_refs r JOIN documents d ON d.id=r.document_id "
            "WHERE r.cited=1 GROUP BY d.id ORDER BY references_count DESC, d.name LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def questions_per_day(days: int = 14) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT substr(created_at,1,10) AS day, COUNT(*) AS n FROM messages "
            "WHERE role='user' AND created_at >= date('now', ?) GROUP BY day ORDER BY day",
            (f"-{days - 1} days",),
        ).fetchall()
    return [dict(r) for r in rows]


def co_citation_edges() -> list[dict]:
    """Pairs of documents cited together in the same answer (real retrieval relationships)."""
    with connect() as c:
        rows = c.execute(
            "SELECT a.document_id AS source, b.document_id AS target, "
            "COUNT(DISTINCT a.message_id) AS weight "
            "FROM source_refs a JOIN source_refs b "
            "ON a.message_id=b.message_id AND a.document_id < b.document_id "
            "WHERE a.cited=1 AND b.cited=1 GROUP BY a.document_id, b.document_id"
        ).fetchall()
    return [dict(r) for r in rows]
