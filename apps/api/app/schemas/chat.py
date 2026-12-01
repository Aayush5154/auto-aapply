"""Chat, message and filter-state schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ConversationOut(ORMModel):
    id: uuid.UUID
    title: str
    last_message_at: datetime | None = None
    archived_at: datetime | None = None
    created_at: datetime | None = None


class ConversationCreate(BaseModel):
    title: str | None = Field(default=None, max_length=200)


class MessageOut(ORMModel):
    id: uuid.UUID
    role: str
    content: str
    tool_calls: list = Field(default_factory=list)
    citations: list = Field(default_factory=list)
    token_usage: dict = Field(default_factory=dict)
    created_at: datetime


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    search: bool = True


class FilterStateOut(BaseModel):
    version: int
    filters: dict[str, Any] = Field(default_factory=dict)
    provenance: dict[str, Any] = Field(default_factory=dict)
    chips: list[dict] = Field(default_factory=list)
    summary: str = ""
    updated_at: datetime | None = None


class FilterPatchIn(BaseModel):
    """UI chip edits mirror what the chat extractor would produce."""

    filters: dict[str, Any]
    replace_keys: list[str] | None = None


class ChipIn(BaseModel):
    key: str
    value: Any
    remove: bool = False
