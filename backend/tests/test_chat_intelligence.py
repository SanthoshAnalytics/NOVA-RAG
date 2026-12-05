"""Greetings / small talk / general questions / hybrid retrieval. Offline: hashing embedder, no API key."""
import pytest

from app.services import intent, retriever
from app.services.runtime_settings import get_runtime_config
from tests.helpers import ask, upload_ok

HANDBOOK = b"""# Student Handbook

## Attendance
Students may be absent for at most 6 days per semester. After 6 absences a written warning is issued.

## Library
The library opens at 8 am and closes at 10 pm on weekdays. Overdue books cost 50 cents per day.

## Laptops
Code ZX-4471 identifies the loaner laptop programme. Loaner laptops must be returned within 14 days.
"""


@pytest.mark.parametrize("msg", ["Hi", "hello", "Hey!", "Good morning", "good evening!", "Hi NOVA", "hey there"])
def test_greetings_answered_without_documents_or_key(client, msg, monkeypatch):
    monkeypatch.setattr(retriever, "get_embedder", lambda: (_ for _ in ()).throw(AssertionError("no embedder")))
    r = ask(client, msg)
    assert r["sources"] == [] and "error" not in r["by"]
    assert any(w in r["answer"] for w in ("Hello", "Good "))
    assert "NOVA" in r["answer"]


@pytest.mark.parametrize("msg,expect", [
    ("How are you?", "doing great"), ("Thank you", "welcome"), ("thanks!", "welcome"),
    ("Bye", "Goodbye"), ("good night", "Good night"), ("who are you", "NOVA"), ("what can you do", "documents"),
])
def test_casual_conversation(client, msg, expect):
    r = ask(client, msg)
    assert expect.lower() in r["answer"].lower() and r["sources"] == []


def test_simple_everyday_questions(client):
    assert "= **28**" in ask(client, "what is 12 + 16?")["answer"]
    assert "**1,024**" in ask(client, "2^10")["answer"] or "**1024**" in ask(client, "2^10")["answer"]
    assert "Today is" in ask(client, "what is the date today")["answer"]
    assert "It's" in ask(client, "what time is it?")["answer"]
    assert intent.classify("__import__('os').system('x')").kind == "question"  # never evaluated
    assert intent.safe_math("9**9**9") is None


def test_greeting_plus_question_is_still_a_question():
    assert intent.classify("hello, what is the refund policy?").kind == "question"
    assert intent.classify("thanks for the absence policy, how many days is it").kind == "question"


def test_greeting_mentions_documents_when_some_exist(client):
    upload_ok(client, "handbook.md", HANDBOOK)
    assert "your documents" in ask(client, "hello")["answer"].lower()


def test_general_question_without_model_is_honest(client, monkeypatch):
    from app.services import rag_pipeline

    monkeypatch.setattr(rag_pipeline, "llm_status", lambda s: {"configured": False, "provider": "openai"})
    r = ask(client, "What is the capital of France?")
    assert "AI model" in r["answer"] and r["sources"] == []


def test_general_question_uses_model_and_is_labelled(client, monkeypatch):
    from app.services import rag_pipeline

    class Fake:
        async def stream(self, messages, **kw):
            assert "not about their uploaded documents" in messages[0]["content"]
            yield "Paris."

    monkeypatch.setattr(rag_pipeline, "llm_status", lambda s: {"configured": True, "provider": "openai"})
    monkeypatch.setattr(rag_pipeline, "get_llm_service", lambda: Fake())
    r = ask(client, "What is the capital of France?")
    assert r["answer"].startswith("*General answer, not from your documents.*") and r["answer"].endswith("Paris.")
    assert r["sources"] == []


def test_document_question_gets_cited_passages(client):
    upload_ok(client, "handbook.md", HANDBOOK)
    r = ask(client, "How many days can students be absent per semester?")
    assert r["sources"] and r["sources"][0]["document_name"] == "handbook.md"
    assert "6 days" in r["sources"][0]["excerpt"] or any("6 days" in s["excerpt"] for s in r["sources"])
    assert "[1]" in r["answer"]


def test_keyword_search_rescues_exact_codes(client):
    upload_ok(client, "handbook.md", HANDBOOK)
    r = ask(client, "ZX-4471")
    assert r["sources"] and "ZX-4471" in r["sources"][0]["excerpt"]


def test_not_found_is_explicit_and_returns_no_passages(client):
    upload_ok(client, "handbook.md", HANDBOOK)
    r = ask(client, "What does the document say about quantum chromodynamics?")
    assert r["sources"] == []
    assert "couldn't find a clear answer in your documents" in r["answer"]


def test_multiple_relevant_passages_are_returned(client):
    text = b"# Plan\n\n## Fees\nTuition fees are paid in two instalments.\n\n## Fee waivers\nFee waivers are available for students in need of fees support.\n\n## Fees deadline\nThe fees deadline is 1 June.\n"
    upload_ok(client, "fees.md", text)
    r = ask(client, "tell me about fees in the document")
    assert len(r["sources"]) >= 2
    assert len({s["chunk_id"] for s in r["sources"]}) == len(r["sources"])


def test_scoped_to_collection_keyword_index_respects_scope(client):
    c = client.post("/api/collections", json={"name": "A", "color": "#7c3aed"}).json()
    upload_ok(client, "handbook.md", HANDBOOK, collection_id=c["id"])
    upload_ok(client, "other.md", b"# Other\n\nThe loaner ZX-4471 is mentioned here too.\n")
    r = ask(client, "ZX-4471", collection_id=c["id"])
    assert r["sources"] and all(s["document_name"] == "handbook.md" for s in r["sources"])


def test_index_refreshes_after_delete(client):
    doc = upload_ok(client, "handbook.md", HANDBOOK)
    assert ask(client, "ZX-4471")["sources"]
    client.delete(f"/api/documents/{doc['id']}")
    assert not ask(client, "ZX-4471")["sources"]


def test_tokenizer_and_defaults():
    assert retriever.tokenize("The absences allowed") == ["absenc", "allowed"] or "absenc" in retriever.tokenize("absences")
    assert get_runtime_config().chunk_size <= 800
