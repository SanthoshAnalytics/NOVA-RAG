"""Chat endpoints: streaming question answering, conversations, feedback, suggestions."""
from __future__ import annotations

import json
from typing import Any, AsyncIterator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.database import repository as repo
from app.models.schemas import ChatRequest, ConversationRename, FeedbackIn
from app.services.rag_pipeline import run_chat

router = APIRouter(prefix="/api", tags=["chat"])


def _sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(body: ChatRequest):
    if body.collection_id and repo.get_collection(body.collection_id) is None:
        raise HTTPException(status_code=404, detail="That collection does not exist.")
    if body.conversation_id and repo.get_conversation_row(body.conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")

    async def stream() -> AsyncIterator[str]:
        async for event, data in run_chat(body.question, body.conversation_id, body.collection_id, debug=body.debug):
            yield _sse(event, data)

    return StreamingResponse(
        stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.get("/conversations")
def list_conversations():
    return repo.list_conversations()


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str):
    conv = repo.get_conversation_row(conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {**conv, "messages": repo.list_messages(conversation_id)}


@router.patch("/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, body: ConversationRename):
    if not repo.rename_conversation(conversation_id, body.title.strip()):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return repo.get_conversation_row(conversation_id)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str):
    if not repo.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")


@router.put("/messages/{message_id}/feedback", status_code=204)
def set_feedback(message_id: str, body: FeedbackIn):
    if not repo.set_message_feedback(message_id, body.feedback):
        raise HTTPException(status_code=404, detail="Answer not found.")


@router.get("/suggestions")
def suggestions(collection_id: str | None = None):
    """Starter questions built from the real titles and section headings of indexed documents."""
    docs = [d for d in repo.list_documents(status="indexed", collection_id=collection_id)][:4]
    questions: list[dict[str, str]] = []
    for d in docs:
        title = d["name"].rsplit(".", 1)[0]
        questions.append({"question": f"Give me a summary of {title}.", "document": d["name"]})
        for section in d["outline"][1:3]:
            leaf = section.split(" > ")[-1]
            questions.append({"question": f"What does the “{leaf}” section of {title} say?", "document": d["name"]})
    return questions[:6]
