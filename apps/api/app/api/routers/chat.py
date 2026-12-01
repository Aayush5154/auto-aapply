"""Conversations, streaming chat turns and versioned filters."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime

import orjson
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, require_csrf
from app.core.db import SessionLocal, get_session
from app.core.errors import NotFound
from app.core.ratelimit import enforce
from app.models import Conversation, Message, User
from app.schemas.chat import (
    ConversationCreate,
    ConversationOut,
    FilterPatchIn,
    FilterStateOut,
    MessageOut,
    SendMessageIn,
)
from app.services.chat import agent
from app.services.chat import filters as flt

log = logging.getLogger(__name__)

router = APIRouter(prefix="/conversations", tags=["chat"])


async def _owned_conversation(session: AsyncSession, user: User,
                              conversation_id: uuid.UUID) -> Conversation:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user.id,
        )
    )
    if conversation is None:
        raise NotFound("Conversation not found.", code="conversation_not_found")
    return conversation


def _sse(event: dict) -> bytes:
    payload = orjson.dumps(event.get("data", {}), default=str).decode("utf-8")
    return f"event: {event.get('event', 'message')}\ndata: {payload}\n\n".encode()


@router.post("", response_model=ConversationOut, status_code=201)
async def create_conversation(payload: ConversationCreate,
                              user: User = Depends(current_user),
                              session: AsyncSession = Depends(get_session),
                              _: None = Depends(require_csrf)) -> ConversationOut:
    conversation = Conversation(
        user_id=user.id, title=(payload.title or "New search")[:200],
    )
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return ConversationOut.model_validate(conversation)


@router.get("", response_model=list[ConversationOut])
async def list_conversations(include_archived: bool = Query(default=False),
                             user: User = Depends(current_user),
                             session: AsyncSession = Depends(get_session)
                             ) -> list[ConversationOut]:
    query = select(Conversation).where(Conversation.user_id == user.id)
    if not include_archived:
        query = query.where(Conversation.archived_at.is_(None))
    rows = (await session.scalars(
        query.order_by(Conversation.last_message_at.desc().nullslast(),
                       Conversation.created_at.desc()).limit(100)
    )).all()
    return [ConversationOut.model_validate(row) for row in rows]


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(conversation_id: uuid.UUID,
                           user: User = Depends(current_user),
                           session: AsyncSession = Depends(get_session)) -> ConversationOut:
    return ConversationOut.model_validate(
        await _owned_conversation(session, user, conversation_id)
    )


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: uuid.UUID,
                              user: User = Depends(current_user),
                              session: AsyncSession = Depends(get_session),
                              _: None = Depends(require_csrf)) -> None:
    conversation = await _owned_conversation(session, user, conversation_id)
    await session.delete(conversation)
    await session.commit()


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(conversation_id: uuid.UUID,
                        before: datetime | None = Query(default=None),
                        limit: int = Query(default=50, ge=1, le=200),
                        user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session)) -> list[MessageOut]:
    conversation = await _owned_conversation(session, user, conversation_id)
    query = select(Message).where(Message.conversation_id == conversation.id)
    if before is not None:
        query = query.where(Message.created_at < before)
    rows = (await session.scalars(
        query.order_by(Message.created_at.desc()).limit(limit)
    )).all()
    return [MessageOut.model_validate(row) for row in reversed(rows)]


@router.post("/{conversation_id}/messages")
async def send_message(conversation_id: uuid.UUID, payload: SendMessageIn,
                       request: Request, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session),
                       _: None = Depends(require_csrf)) -> StreamingResponse:
    await _owned_conversation(session, user, conversation_id)
    enforce(f"chat:{user.id}", limit=20, window_seconds=60)

    user_id = user.id

    async def event_stream():
        # A streaming response outlives the request-scoped session in some
        # Starlette versions, so this generator owns its session explicitly.
        async with SessionLocal() as stream_session:
            conversation = await stream_session.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user_id:
                yield _sse({"event": "error",
                            "data": {"code": "conversation_not_found",
                                     "message": "Conversation not found."}})
                return
            try:
                async for event in agent.stream_turn(
                    stream_session, user_id=user_id, conversation=conversation,
                    text=payload.content, do_search=payload.search,
                ):
                    yield _sse(event)
                    if event.get("event") == "done":
                        break
            except Exception:  # noqa: BLE001
                log.exception("chat stream failed")
                yield _sse({"event": "error",
                            "data": {"code": "chat_failed",
                                     "message": "Something went wrong mid-turn. "
                                                "Nothing was invented to fill the gap."}})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{conversation_id}/filters", response_model=FilterStateOut)
async def get_filters(conversation_id: uuid.UUID, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> FilterStateOut:
    conversation = await _owned_conversation(session, user, conversation_id)
    current, provenance, version, state = await agent.load_state(session, conversation.id)
    return FilterStateOut(
        version=version,
        filters=current,
        provenance=provenance,
        chips=flt.filter_chips(current),
        summary=flt.summarize(current),
        updated_at=getattr(state, "created_at", None),
    )


@router.patch("/{conversation_id}/filters", response_model=FilterStateOut)
async def patch_filters(conversation_id: uuid.UUID, payload: FilterPatchIn,
                        user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session),
                        _: None = Depends(require_csrf)) -> FilterStateOut:
    conversation = await _owned_conversation(session, user, conversation_id)
    state = await agent.apply_manual_filters(
        session, user_id=user.id, conversation_id=conversation.id,
        updates=payload.filters, replace_keys=payload.replace_keys,
    )
    await session.commit()
    current = {**flt.empty_filters(), **(state.filters or {})}
    return FilterStateOut(
        version=state.version,
        filters=current,
        provenance=state.provenance or {},
        chips=flt.filter_chips(current),
        summary=flt.summarize(current),
        updated_at=state.created_at,
    )


@router.post("/{conversation_id}/reset-filters", response_model=FilterStateOut)
async def reset_filters(conversation_id: uuid.UUID, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session),
                        _: None = Depends(require_csrf)) -> FilterStateOut:
    conversation = await _owned_conversation(session, user, conversation_id)
    state = await agent.reset_filters(
        session, user_id=user.id, conversation_id=conversation.id,
    )
    await session.commit()
    current = {**flt.empty_filters(), **(state.filters or {})}
    return FilterStateOut(
        version=state.version,
        filters=current,
        chips=[],
        summary=flt.summarize(current),
        updated_at=state.created_at,
    )
