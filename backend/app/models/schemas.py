"""Pydantic request/response schemas."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

DocStatus = Literal["uploading", "processing", "indexed", "failed"]


class DocumentOut(BaseModel):
    id: str
    name: str
    original_filename: str
    ext: str
    size_bytes: int
    status: DocStatus
    error: str | None = None
    collection_id: str | None = None
    collection_name: str | None = None
    page_count: int | None = None
    chunk_count: int = 0
    char_count: int = 0
    outline: list[str] = []
    created_at: str
    updated_at: str
    indexed_at: str | None = None


class DocumentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    collection_id: str | None = None
    clear_collection: bool = False

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = re.sub(r"[\x00-\x1f\x7f]", "", v).strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#4f46e5", pattern=r"^#[0-9a-fA-F]{6}$")

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = re.sub(r"[\x00-\x1f\x7f]", "", v).strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v


class CollectionOut(BaseModel):
    id: str
    name: str
    color: str
    document_count: int = 0
    created_at: str


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    collection_id: str | None = None
    debug: bool = False  # developer mode: also stream retrieval internals (never saved)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Please type a question.")
        return v


class FeedbackIn(BaseModel):
    feedback: Literal["up", "down"] | None


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=80)


class SettingsUpdate(BaseModel):
    top_k: int | None = None
    similarity_threshold: float | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
