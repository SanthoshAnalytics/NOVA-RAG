"""Uploads, validation, deletion, chat persistence, settings secrecy, analytics and error handling."""
import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.database import repository as repo
from app.services import llm_service
from app.services.llm_service import LLMError, LLMService, llm_status
from app.services.vector_store import get_vector_store
from tests.helpers import ask, parse_sse, upload, upload_ok


# --------------------------------------------------------------------- health
def test_health_endpoint(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["documents"] == 0 and "llm_configured" in body


# -------------------------------------------------------------------- uploads
def test_upload_indexes_document_and_reports_metadata(client, handbook_bytes):
    doc = upload_ok(client, "handbook.md", handbook_bytes)
    assert doc["status"] == "indexed" and doc["chunk_count"] > 5 and doc["size_bytes"] == len(handbook_bytes)
    assert doc["outline"] and doc["error"] is None
    assert get_vector_store().count_for_document(doc["id"]) == doc["chunk_count"]


def test_unsupported_extension_rejected(client):
    r = upload(client, "malware.exe", b"MZ\x90\x00")
    assert r.status_code == 415 and "PDF" in r.json()["detail"]


def test_fake_pdf_rejected(client):
    r = upload(client, "fake.pdf", b"just some text pretending to be a pdf")
    assert r.status_code == 422 and "not a valid PDF" in r.json()["detail"]


def test_binary_file_renamed_to_txt_rejected(client):
    assert upload(client, "image.txt", b"\x89PNG\r\n\x1a\n\x00\x00\x00").status_code == 422


def test_empty_file_rejected(client):
    assert upload(client, "empty.txt", b"").status_code == 422


def test_oversized_upload_rejected_and_nothing_left_on_disk(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    r = upload(client, "big.txt", b"a" * (1024 * 1024 + 10))
    assert r.status_code == 413 and "1 MB" in r.json()["detail"]
    assert list(get_settings().uploads_dir.glob("*")) == []


def test_duplicate_upload_rejected(client, handbook_bytes):
    first = upload_ok(client, "handbook.md", handbook_bytes)
    r = upload(client, "copy-of-handbook.md", handbook_bytes)
    assert r.status_code == 409 and r.json()["document"]["id"] == first["id"]
    assert len(client.get("/api/documents").json()) == 1


def test_path_traversal_filename_is_neutralised(client):
    r = upload(client, "../../../etc/evil.txt", b"hello there friend")
    assert r.status_code == 202
    assert r.json()["name"] == "evil.txt"
    stored = list(get_settings().uploads_dir.glob("*"))
    assert len(stored) == 1 and stored[0].parent == get_settings().uploads_dir


def test_corrupt_pdf_marks_document_failed_and_retry_works(client):
    r = upload(client, "broken.pdf", b"%PDF-1.4\nnot a real pdf body")
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "failed" and "could not be read" in doc["error"]
    assert get_vector_store().count() == 0
    retry = client.post(f"/api/documents/{doc['id']}/reprocess")
    assert retry.status_code == 202
    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == "failed"  # still broken, still handled


def test_scanned_pdf_without_text_fails_with_helpful_message(client):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    import io

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(50, 50, 200, 200)  # a drawing but no text, like a scanned page
    c.showPage()
    c.save()
    r = upload(client, "scan.pdf", buf.getvalue())
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "failed" and "scanned" in doc["error"]


def test_listing_filters_and_search(client, handbook_bytes, pdf_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    upload_ok(client, "product.pdf", pdf_bytes)
    upload(client, "bad.pdf", b"%PDF- nope")
    assert len(client.get("/api/documents").json()) == 3
    assert [d["name"] for d in client.get("/api/documents", params={"search": "hand"}).json()] == ["handbook.md"]
    assert len(client.get("/api/documents", params={"ext": ".pdf"}).json()) == 2
    assert [d["name"] for d in client.get("/api/documents", params={"status": "failed"}).json()] == ["bad.pdf"]
    assert client.get("/api/documents", params={"status": "bogus"}).status_code == 422
    assert client.get("/api/documents", params={"search": "100%_"}).json() == []  # wildcards are escaped


def test_rename_document_updates_citations(client, handbook_bytes):
    doc = upload_ok(client, "handbook.md", handbook_bytes)
    assert client.patch(f"/api/documents/{doc['id']}", json={"name": "  Student Guide  "}).json()["name"] == "Student Guide"
    assert ask(client, "library hours")["sources"][0]["document_name"] == "Student Guide"
    assert client.patch(f"/api/documents/{doc['id']}", json={"name": "   "}).status_code == 422


def test_preview_serves_original_file_safely(client, handbook_bytes):
    doc = upload_ok(client, "handbook.md", handbook_bytes)
    r = client.get(f"/api/documents/{doc['id']}/file")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    assert r.headers["x-content-type-options"] == "nosniff" and r.content == handbook_bytes


# ------------------------------------------------------------------- deletion
def test_delete_removes_metadata_file_and_vectors(client, handbook_bytes, pdf_bytes):
    keep = upload_ok(client, "product.pdf", pdf_bytes)
    doc = upload_ok(client, "handbook.md", handbook_bytes)
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert client.get(f"/api/documents/{doc['id']}").status_code == 404
    assert get_vector_store().document_ids() == {keep["id"]}  # no orphaned vectors
    assert get_vector_store().count_for_document(doc["id"]) == 0
    assert len(list(get_settings().uploads_dir.glob("*"))) == 1
    assert ask(client, "When is the library open?")["sources"] == [] or all(
        s["document_id"] != doc["id"] for s in ask(client, "library hours")["sources"])


def test_delete_unknown_document_is_404(client):
    assert client.delete("/api/documents/nope").status_code == 404


def test_startup_reconciliation_removes_orphans_and_flags_interrupted(client, handbook_bytes):
    from app.main import reconcile_startup_state
    from app.services.embeddings import HashingEmbedder

    doc = upload_ok(client, "handbook.md", handbook_bytes)
    store = get_vector_store()
    store.add_chunks(ids=["ghost:0"], embeddings=HashingEmbedder().embed_documents(["ghost"]), texts=["ghost"],
                     metadatas=[{"document_id": "ghost", "document_name": "g", "page": 0, "section": "", "collection_id": ""}])
    repo.update_document(doc["id"], status="processing")
    reconcile_startup_state()
    assert store.document_ids() == set()  # orphan removed and the interrupted doc's vectors cleared
    after = client.get(f"/api/documents/{doc['id']}").json()
    assert after["status"] == "failed" and "interrupted" in after["error"]


def test_clear_knowledge_requires_confirmation_and_wipes_everything(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    assert client.post("/api/settings/clear-knowledge", json={}).status_code == 400
    assert client.get("/api/documents").json() != []
    assert client.post("/api/settings/clear-knowledge", json={"confirm": True}).json() == {"removed": 1}
    assert client.get("/api/documents").json() == [] and get_vector_store().count() == 0
    assert list(get_settings().uploads_dir.glob("*")) == []


# ----------------------------------------------------------------------- chat
def test_chat_history_persists_and_can_continue(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    first = ask(client, "When is the library open?")
    cid = first["by"]["conversation"][0]["conversation_id"]
    second = ask(client, "What about parking?", conversation_id=cid)
    assert second["by"]["conversation"][0]["conversation_id"] == cid
    conv = client.get(f"/api/conversations/{cid}").json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]
    assert conv["title"] == "When is the library open?"
    assert conv["messages"][3]["sources"], "sources are stored with the answer"
    assert [c["id"] for c in client.get("/api/conversations").json()] == [cid]


def test_short_followup_uses_previous_question_for_search(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    first = ask(client, "Tell me about tuition payment and refunds")
    cid = first["by"]["conversation"][0]["conversation_id"]
    follow = ask(client, "and the deadline?", conversation_id=cid)
    assert follow["sources"]  # "and the deadline?" alone has almost no searchable content


def test_feedback_and_delete_conversation(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    r = ask(client, "When is the library open?")
    mid = r["by"]["done"][0]["message_id"]
    assert client.put(f"/api/messages/{mid}/feedback", json={"feedback": "up"}).status_code == 204
    assert client.get("/api/analytics").json()["feedback_up"] == 1
    assert client.put(f"/api/messages/{mid}/feedback", json={"feedback": "meh"}).status_code == 422
    cid = r["by"]["conversation"][0]["conversation_id"]
    assert client.delete(f"/api/conversations/{cid}").status_code == 204
    assert client.get(f"/api/conversations/{cid}").status_code == 404


def test_clear_chat_history(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    ask(client, "library hours")
    assert client.post("/api/settings/clear-chats", json={}).status_code == 400
    assert client.post("/api/settings/clear-chats", json={"confirm": True}).json()["removed"] == 1
    assert client.get("/api/conversations").json() == []


def test_suggestions_are_built_from_real_document_titles_and_headings(client, handbook_bytes):
    assert client.get("/api/suggestions").json() == []
    upload_ok(client, "handbook.md", handbook_bytes)
    qs = [s["question"] for s in client.get("/api/suggestions").json()]
    assert qs and qs[0] == "Give me a summary of handbook."
    assert any("Application deadlines" in q or "Required documents" in q for q in qs)


# --------------------------------------------------------------- API errors
def test_chat_validation_errors_are_friendly(client):
    r = client.post("/api/chat", json={"question": "   "})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert client.post("/api/chat", json={"question": "x" * 4001}).status_code == 422
    assert client.post("/api/chat", json={}).status_code == 422
    assert client.post("/api/chat", json={"question": "hi", "conversation_id": "missing"}).status_code == 404
    assert client.post("/api/chat", json={"question": "hi", "collection_id": "missing"}).status_code == 404


def test_not_found_and_conflict_errors(client):
    assert client.get("/api/documents/zzz").status_code == 404
    assert client.get("/api/conversations/zzz").status_code == 404
    assert client.delete("/api/collections/zzz").status_code == 404
    assert client.post("/api/documents/zzz/reprocess").status_code == 404
    assert client.post("/api/collections", json={"name": "A"}).status_code == 201
    dup = client.post("/api/collections", json={"name": "a"})
    assert dup.status_code == 409 and "already exists" in dup.json()["detail"]
    assert client.post("/api/collections", json={"name": "B", "color": "red"}).status_code == 422


def test_unhandled_errors_do_not_leak_stack_traces(client, monkeypatch):
    def boom():
        raise RuntimeError("secret internal detail /home/user/file.py")

    monkeypatch.setattr(repo, "list_collections", boom)
    from fastapi.testclient import TestClient
    from app.main import app

    safe = TestClient(app, raise_server_exceptions=False)
    r = safe.get("/api/collections")
    assert r.status_code == 500 and "secret internal detail" not in r.text and "Traceback" not in r.text


def test_deleting_collection_keeps_documents(client, handbook_bytes):
    cid = client.post("/api/collections", json={"name": "Temp"}).json()["id"]
    doc = upload_ok(client, "handbook.md", handbook_bytes, collection_id=cid)
    assert client.get("/api/collections").json()[0]["document_count"] == 1
    assert client.delete(f"/api/collections/{cid}").status_code == 204
    assert client.get(f"/api/documents/{doc['id']}").json()["collection_id"] is None
    assert ask(client, "library hours")["sources"]  # still searchable, now unassigned


# ----------------------------------------------------------- settings/secrets
def test_api_key_never_appears_in_responses(client, monkeypatch):
    from pydantic import SecretStr

    monkeypatch.setattr(get_settings(), "llm_api_key", SecretStr("sk-super-secret-123"))
    monkeypatch.setattr(get_settings(), "llm_provider", "openai")
    for path in ("/api/settings", "/api/health"):
        assert "sk-super-secret-123" not in client.get(path).text
    assert llm_status()["configured"] is True and "sk-super" not in str(llm_status())
    assert "sk-super" not in repr(get_settings())


def test_retrieval_settings_validation_and_persistence(client):
    ok = client.put("/api/settings", json={"top_k": 6, "similarity_threshold": 0.4}).json()
    assert ok["retrieval"]["top_k"] == 6 and ok["retrieval"]["similarity_threshold"] == 0.4
    assert client.get("/api/settings").json()["retrieval"]["top_k"] == 6
    assert client.put("/api/settings", json={"top_k": 99}).status_code == 422
    assert client.put("/api/settings", json={"chunk_size": 300, "chunk_overlap": 300}).status_code == 422
    reset = client.post("/api/settings/reset-retrieval").json()
    assert reset["retrieval"]["top_k"] == 4


def test_top_k_setting_changes_retrieval(client, handbook_bytes):
    upload_ok(client, "handbook.md", handbook_bytes)
    client.put("/api/settings", json={"top_k": 1, "similarity_threshold": 0.0})
    assert len(ask(client, "tuition refunds library parking")["sources"]) == 1
    client.put("/api/settings", json={"top_k": 5})
    assert len(ask(client, "tuition refunds library parking")["sources"]) == 5


# ------------------------------------------------------- analytics and atlas
def test_analytics_empty_state_has_no_fabricated_numbers(client):
    a = client.get("/api/analytics").json()
    assert a["total_documents"] == 0 and a["total_chunks"] == 0 and a["total_questions"] == 0
    assert a["processing_success_rate"] is None and a["top_documents"] == []
    assert len(a["questions_per_day"]) == 14 and sum(d["questions"] for d in a["questions_per_day"]) == 0


def test_analytics_reflects_real_activity(client, handbook_bytes):
    doc = upload_ok(client, "handbook.md", handbook_bytes)
    upload(client, "bad.pdf", b"%PDF- nope")
    ask(client, "When is the library open?")
    ask(client, "How much is parking?")
    a = client.get("/api/analytics").json()
    assert a["total_documents"] == 2 and a["indexed_documents"] == 1 and a["failed_documents"] == 1
    assert a["total_chunks"] == doc["chunk_count"] and a["total_conversations"] == 2 and a["total_questions"] == 2
    assert a["processing_success_rate"] == 0.5
    assert a["top_documents"][0]["name"] == "handbook.md" and a["top_documents"][0]["references_count"] == 2
    assert sum(d["questions"] for d in a["questions_per_day"]) == 2
    kinds = [e["kind"] for e in a["recent_activity"]]
    assert "indexed" in kinds and "failed" in kinds and "upload" in kinds


def test_atlas_uses_real_metadata_and_relationships(client, handbook_bytes, pdf_bytes):
    assert client.get("/api/atlas").json()["nodes"] == []
    a = upload_ok(client, "handbook.md", handbook_bytes)
    b = upload_ok(client, "product.pdf", pdf_bytes)
    ask(client, "When is the library open?")
    atlas = client.get("/api/atlas", params={"min_similarity": 0.0}).json()
    nodes = {n["id"]: n for n in atlas["nodes"]}
    assert set(nodes) == {a["id"], b["id"]} and nodes[a["id"]]["chunk_count"] == a["chunk_count"]
    assert nodes[a["id"]]["used_in_latest_answer"] is True and nodes[b["id"]]["used_in_latest_answer"] is False
    assert any(e["kind"] == "similar" for e in atlas["edges"])
    strict = client.get("/api/atlas", params={"min_similarity": 0.99}).json()
    assert strict["edges"] == []  # no edges are invented when documents are not related


# --------------------------------------------------------------- LLM service
def _stream_body(*pieces: str) -> bytes:
    lines = [f'data: {{"choices":[{{"delta":{{"content":"{p}"}}}}]}}\n\n' for p in pieces]
    return ("".join(lines) + "data: [DONE]\n\n").encode()


async def _collect(service: LLMService) -> str:
    return "".join([p async for p in service.stream([{"role": "user", "content": "hi"}])])


@pytest.fixture()
def openai_service(monkeypatch):
    from pydantic import SecretStr

    s = get_settings().model_copy(update={"llm_provider": "openai", "llm_api_key": SecretStr("sk-test-key")})
    real = httpx.AsyncClient

    def install(handler):
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    async def no_sleep(_):
        return None

    monkeypatch.setattr(llm_service.asyncio, "sleep", no_sleep)
    return LLMService(s), install


async def test_openai_stream_parses_sse(openai_service):
    service, install = openai_service
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, content=_stream_body("Hel", "lo"))

    install(handler)
    assert await _collect(service) == "Hello" and seen["auth"] == "Bearer sk-test-key"


async def test_openai_rate_limit_is_retried_then_succeeds(openai_service):
    service, install = openai_service
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, content=_stream_body("ok"))

    install(handler)
    assert await _collect(service) == "ok" and calls["n"] == 3


@pytest.mark.parametrize(
    "status,fragment",
    [(401, "rejected the API key"), (404, "not found"), (429, "rate limiting"), (500, "temporary problem")],
)
async def test_openai_errors_are_translated_and_never_echo_provider_body(openai_service, status, fragment):
    service, install = openai_service
    install(lambda r: httpx.Response(status, json={"error": {"message": "Incorrect API key provided: sk-test-key"}}))
    with pytest.raises(LLMError) as exc:
        await _collect(service)
    assert fragment in str(exc.value) and "sk-test" not in str(exc.value)


async def test_network_failure_is_reported_cleanly(openai_service):
    service, install = openai_service

    def handler(request):
        raise httpx.ConnectError("boom", request=request)

    install(handler)
    with pytest.raises(LLMError, match="Could not reach"):
        await _collect(service)


async def test_missing_api_key_falls_back_to_showing_passages():
    """No key yet must not be an error: NOVA shows the matching passages and says why."""
    s = get_settings().model_copy(update={"llm_provider": "openai", "llm_api_key": SecretStr("")})
    svc = LLMService(s)
    out = "".join([p async for p in svc.stream([], passages=["Library opens at 8am."], question="q")])
    assert "No AI model is connected" in out and "Library opens at 8am. [1]" in out


async def test_ollama_stream_and_missing_model(monkeypatch):
    s = get_settings().model_copy(update={"llm_provider": "ollama", "llm_model": "llama3.2"})
    real = httpx.AsyncClient

    def install(handler):
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))

    ndjson = b'{"message":{"content":"Hi "},"done":false}\n{"message":{"content":"there"},"done":false}\n{"done":true}\n'
    install(lambda r: httpx.Response(200, content=ndjson))
    assert await _collect(LLMService(s)) == "Hi there"
    install(lambda r: httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(LLMError, match="ollama pull"):
        await _collect(LLMService(s))


def test_chat_endpoint_without_key_still_answers_with_passages(client, handbook_bytes, monkeypatch):
    upload_ok(client, "handbook.md", handbook_bytes)
    monkeypatch.setattr(get_settings(), "llm_provider", "openai")
    r = client.post("/api/chat", json={"question": "When is the library open?"})
    events = dict(parse_sse(r.text))
    assert "sources" in events and events["sources"]["sources"], "retrieval still works"
    assert "error" not in events, "a missing key is not an error"
    conv = client.get("/api/conversations").json()[0]["id"]
    last = client.get(f"/api/conversations/{conv}").json()["messages"][-1]
    assert not last["error"] and "No AI model is connected" in last["content"]


def test_health_reports_embedding_status(client):
    body = client.get("/api/health").json()
    assert body["embedding_ready"] is True and body["embedding_error"] is None


def test_empty_knowledge_base_never_loads_the_embedding_model(client, monkeypatch):
    """Saying "hi" before uploading anything must not trigger a model download."""
    from app.services import retriever

    def boom():
        raise AssertionError("embedder must not be used when nothing is indexed")

    monkeypatch.setattr(retriever, "get_embedder", boom)
    events = dict(parse_sse(client.post("/api/chat", json={"question": "hi"}).text))
    assert "Hello" in "".join(
        e["text"] for ev, e in parse_sse(client.post("/api/chat", json={"question": "hi"}).text) if ev == "token")
    assert "error" not in events
    # a real document question with an empty library still gets the plain upload notice, also without the model
    r = client.post("/api/chat", json={"question": "What does the document say about fees?"})
    assert "no documents ready to search" in "".join(e["text"] for ev, e in parse_sse(r.text) if ev == "token")
