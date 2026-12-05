import json
from typing import Any


def parse_sse(text: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in text.strip().split("\n\n"):
        event, data = "message", ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data += line[5:].strip()
        if data:
            events.append((event, json.loads(data)))
    return events


def upload(client, name: str, content: bytes, mime: str = "application/octet-stream", **form):
    return client.post("/api/documents/upload", files={"file": (name, content, mime)}, data=form)


def upload_ok(client, name: str, content: bytes, **form) -> dict:
    r = upload(client, name, content, **form)
    assert r.status_code == 202, r.text
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "indexed", doc
    return doc


def ask(client, question: str, **extra) -> dict:
    r = client.post("/api/chat", json={"question": question, **extra})
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    by_name: dict[str, list] = {}
    for name, data in events:
        by_name.setdefault(name, []).append(data)
    answer = "".join(d["text"] for d in by_name.get("token", []))
    return {"events": events, "by": by_name, "answer": answer,
            "sources": (by_name.get("sources") or [{}])[0].get("sources", [])}
