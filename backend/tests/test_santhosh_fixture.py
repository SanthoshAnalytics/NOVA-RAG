"""Acceptance fixture from the project brief (test data only; nothing here is hardcoded in the app).
Run `pytest tests/test_santhosh_fixture.py -s` to print every question with NOVA's answer and sources."""
import io

import pytest

from tests.helpers import ask, upload_ok

PROFILE = b"""Profile: Santhosh

Santhosh is a third-year B.Tech student specializing in Artificial Intelligence and Data Science.

Skills:
- Python
- SQL
- Statistics
- Data analysis
- Machine learning
- Tableau

Projects:
- Banking transaction analytics.
- E-commerce sales analytics.
- Manufacturing quality analytics.
- Marketing campaign analytics.
- Supply-chain inventory optimization.
- Intrusion detection.
- Rural triage assistant.
- Solar-flare prediction using solar images and magnetic data.
- NOVA Knowledge Studio, a RAG chatbot with React frontend and Python/FastAPI backend.
"""
NOVA_DOC = b"""Question: What kind of project is Santhosh building?

Answer: NOVA Knowledge Studio is a RAG chatbot project with a React frontend and a Python/FastAPI backend.

Question: What is the purpose of NOVA Knowledge Studio?

Answer: It lets users upload documents and ask questions, retrieving relevant passages and generating answers grounded in them.
"""
TOOLS_DOC = b"""# Beginner-friendly tools

Tools such as spreadsheets and notebooks are friendly for beginners. This guide explains installing editors,
running scripts and reading error messages in a simple, beginner-friendly way.
"""

CASES = [  # (question, words that must appear in the answer, words that must NOT appear)
    ("What kind of project is Santhosh building?", ["NOVA", "RAG chatbot"], ["beginner-friendly"]),
    ("Which technologies are used in NOVA?", ["React", "FastAPI"], ["Banking"]),
    ("What are Santhosh's data analytics skills?", ["Python", "SQL", "Tableau"], ["Intrusion"]),
    ("List his data analytics projects", ["Banking", "E-commerce", "Manufacturing", "Marketing"], ["Intrusion", "Rural"]),
    ("What AI/ML projects has he worked on?", ["Intrusion", "Solar"], []),
    ("What is his educational specialization?", ["Artificial Intelligence and Data Science"], ["Tableau"]),
    ("Which tools are part of his data-analysis workflow?", ["Python", "SQL", "Tableau"], []),
    ("Which project uses solar images and magnetic data?", ["Solar-flare"], ["Banking"]),
    ("What is the purpose of NOVA Knowledge Studio?", ["upload documents", "ask questions"], ["beginner-friendly"]),
    ("Which projects involve supply-chain inventory and manufacturing quality?", ["Supply-chain", "Manufacturing"], ["Intrusion"]),
]


@pytest.fixture()
def loaded(client):
    upload_ok(client, "santhosh_profile.txt", PROFILE)
    upload_ok(client, "nova_docs.txt", NOVA_DOC)
    upload_ok(client, "beginner_tools.md", TOOLS_DOC)
    return client


@pytest.mark.parametrize("question,must,must_not", CASES)
def test_mandatory_questions(loaded, question, must, must_not):
    r = ask(loaded, question)
    print(f"\nQ: {question}\n{r['answer']}\nSources: {[(s['document_name'], s['section']) for s in r['sources']]}")
    assert r["sources"], "document question must return sources"
    for w in must:
        assert w.lower() in r["answer"].lower(), f"answer is missing {w!r}"
    for w in must_not:
        assert w.lower() not in r["answer"].lower(), f"answer contains unrelated {w!r}"
    assert "[1]" in r["answer"] or "[2]" in r["answer"]


def test_tools_document_is_not_the_top_source_for_the_project_question(loaded):
    r = ask(loaded, "What kind of project is Santhosh building?")
    assert r["sources"][0]["document_name"] != "beginner_tools.md"


@pytest.mark.parametrize("q", ["What project is Santhosh developing?", "what is santhosh making?"])
def test_same_meaning_different_wording(loaded, q):
    r = ask(loaded, q)
    assert "NOVA" in r["answer"], r["answer"]


@pytest.mark.parametrize("q", ["Vanakkam", "vanakkam nanba", "Hello", "Good evening", "Who are you?", "What can you do?", "Thank you"])
def test_greetings_and_identity_need_no_key_or_documents(loaded, q):
    r = ask(loaded, q)
    assert r["answer"].strip() and r["sources"] == [] and "error" not in r["by"]
    assert "AI model" not in r["answer"] or q == "What can you do?"


def test_tamil_greeting_replies_in_kind(client):
    assert "Vanakkam" in ask(client, "Vanakkam")["answer"]


def test_answer_not_in_documents_is_reported(loaded):
    for q in ["What is the refund policy in the document?", "What is the warranty period for the espresso machine?",
              "Explain quantum chromodynamics"]:
        r = ask(loaded, q)
        assert r["sources"] == [], (q, [s["excerpt"][:60] for s in r["sources"]])
        assert "couldn't find" in r["answer"].lower() or "no clear answer" in r["answer"].lower()


def test_multi_document_question_combines_documents(client):
    from docx import Document

    def docx_bytes(heading, lines):
        d = Document(); d.add_heading(heading, 1)
        for ln in lines:
            d.add_paragraph(ln, style="List Bullet")
        b = io.BytesIO(); d.save(b); return b.getvalue()

    upload_ok(client, "data_projects.docx", docx_bytes("Data analytics projects", ["Banking transaction analytics", "Supply-chain inventory optimization"]))
    upload_ok(client, "ai_projects.docx", docx_bytes("AI and ML projects", ["Intrusion detection", "Solar-flare prediction"]))
    upload_ok(client, "education.docx", docx_bytes("Education", ["B.Tech in Artificial Intelligence and Data Science"]))
    r = ask(client, "Which projects has Santhosh developed?")
    names = {s["document_name"] for s in r["sources"]}
    assert {"data_projects.docx", "ai_projects.docx"} <= names, names
    assert "education.docx" not in names


def test_debug_event_only_when_requested(loaded):
    plain = ask(loaded, "Which project uses solar images and magnetic data?")
    assert "debug" not in plain["by"]
    r = loaded.post("/api/chat", json={"question": "Which project uses solar images and magnetic data?", "debug": True})
    from tests.helpers import parse_sse
    dbg = dict(parse_sse(r.text)).get("debug")
    assert dbg and dbg["query"]["keywords"] and dbg["reranked"] and dbg["final_context"]
