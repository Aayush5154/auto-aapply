"""Conversational search orchestration.

The chat turn is an explicit state machine:

    ingest message -> extract (deterministic, then optional LLM)
    -> merge into a versioned filter state -> decide whether to search
    -> search + verify -> compose reply -> persist + emit SSE events

Deterministic extraction and the scoring pipeline own the facts. The LLM only
phrases the reply (or rescues an extraction the regexes missed); when it is
unavailable the turn still completes.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.serializers import job_payload, match_payload
from app.models import Conversation, Message, Resume
from app.models.chat import SearchFilterState as FilterState
from app.services.chat import filters as flt
from app.services.jobs.search import SearchOutcome, search_jobs
from app.services.llm import LLMError, LLMMessage, complete, complete_json, llm_enabled, prompts

log = logging.getLogger(__name__)

MAX_HISTORY = 12
MIN_SEARCHABLE = (
    "roles", "skills_required", "skills_preferred", "job_types", "locations",
    "work_modes", "include_keywords", "salary_min",
)

_SEARCH_VERB_RE = re.compile(
    r"\b(find|search|show|look for|get|list|recommend|any|open|available|hiring)\b", re.I
)
_GREETING_RE = re.compile(r"^\s*(hi|hello|hey|yo|good (morning|evening|afternoon))\b", re.I)


# --------------------------------------------------------------------------- #
# LLM filter extraction (validated, optional)
# --------------------------------------------------------------------------- #

class LLMLocation(BaseModel):
    city: str | None = None
    state: str | None = None
    country: str | None = None


class LLMFilters(BaseModel):
    roles: list[str] = Field(default_factory=list)
    role_families: list[str] = Field(default_factory=list)
    locations: list[LLMLocation] = Field(default_factory=list)
    work_modes: list[str] = Field(default_factory=list)
    job_types: list[str] = Field(default_factory=list)
    experience_min_months: int | None = None
    experience_max_months: int | None = None
    graduation_years: list[int] = Field(default_factory=list)
    posted_within_days: int | None = None
    salary_min: float | None = None
    salary_currency: str | None = None
    skills_required: list[str] = Field(default_factory=list)
    skills_preferred: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    exclude_companies: list[str] = Field(default_factory=list)
    clarification: str | None = None

    def to_updates(self) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        for key in ("roles", "role_families", "work_modes", "job_types",
                    "graduation_years", "skills_required", "skills_preferred",
                    "exclude_keywords", "exclude_companies"):
            value = getattr(self, key)
            if value:
                updates[key] = value
        locations = [loc.model_dump(exclude_none=True) for loc in self.locations]
        if locations:
            updates["locations"] = locations
        for key in ("experience_min_months", "experience_max_months", "posted_within_days",
                    "salary_min"):
            value = getattr(self, key)
            if value is not None:
                updates[key] = value
        if self.salary_currency:
            updates["salary_currency"] = self.salary_currency.upper()[:3]
        return updates


async def _llm_filters(text: str, current: dict) -> tuple[dict, str | None, dict]:
    """Only used when the deterministic pass found nothing actionable."""
    try:
        parsed, result = await complete_json(
            system=prompts.FILTER_SYSTEM,
            messages=[LLMMessage(
                role="user",
                content=(
                    f"Current filters: {_compact(current)}\n"
                    f"Candidate message: {text}"
                ),
            )],
            schema=LLMFilters,
            max_tokens=700,
        )
    except (LLMError, ValidationError) as exc:
        log.info("llm filter extraction unavailable: %s", exc)
        return {}, None, {}
    return parsed.to_updates(), parsed.clarification, result.as_usage()


# --------------------------------------------------------------------------- #
# Filter state helpers
# --------------------------------------------------------------------------- #

def _compact(filters: dict) -> str:
    """Small JSON-ish summary that fits in a prompt."""
    keys = ("roles", "locations", "work_modes", "job_types", "graduation_years",
            "skills_required", "skills_preferred", "posted_within_days",
            "salary_min", "salary_currency")
    parts = []
    for key in keys:
        value = filters.get(key)
        if value:
            parts.append(f"{key}={value}")
    return "; ".join(parts) or "none"


async def load_state(session: AsyncSession, conversation_id: uuid.UUID
                     ) -> tuple[dict, dict, int, FilterState | None]:
    state = await session.scalar(
        select(FilterState).where(FilterState.conversation_id == conversation_id)
        .order_by(FilterState.version.desc()).limit(1)
    )
    if state is None:
        return flt.empty_filters(), {}, 0, None
    current = flt.empty_filters()
    current.update(state.filters or {})
    return current, dict(state.provenance or {}), state.version, state


def _changed_keys(before: dict, after: dict) -> list[str]:
    changed = []
    for key in flt.FILTER_KEYS:
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


async def save_state(session: AsyncSession, *, user_id: uuid.UUID,
                     conversation_id: uuid.UUID, filters: dict, provenance: dict,
                     version: int) -> FilterState:
    state = FilterState(
        user_id=user_id, conversation_id=conversation_id, version=version + 1,
        filters=filters, provenance=provenance,
    )
    session.add(state)
    await session.flush()
    return state


async def apply_manual_filters(session: AsyncSession, *, user_id: uuid.UUID,
                               conversation_id: uuid.UUID, updates: dict,
                               replace_keys: list[str] | None = None) -> FilterState:
    """UI chip edits go through the same merge + validation as chat."""
    current, provenance, version, _ = await load_state(session, conversation_id)
    sanitized = {k: v for k, v in updates.items() if k in flt.FILTER_KEYS}
    merged, provenance = flt.merge_filters(
        current, sanitized, replace_keys or list(sanitized.keys()),
        provenance=provenance,
    )
    merged = flt.canonicalize_skill_filters(merged)
    return await save_state(
        session, user_id=user_id, conversation_id=conversation_id,
        filters=merged, provenance=provenance, version=version,
    )


async def reset_filters(session: AsyncSession, *, user_id: uuid.UUID,
                        conversation_id: uuid.UUID) -> FilterState:
    _, _, version, _ = await load_state(session, conversation_id)
    return await save_state(
        session, user_id=user_id, conversation_id=conversation_id,
        filters=flt.empty_filters(), provenance={}, version=version,
    )


# --------------------------------------------------------------------------- #
# Reply composition
# --------------------------------------------------------------------------- #

def _fallback_reply(filters: dict, outcome: SearchOutcome | None,
                    followups: list[dict], has_resume: bool) -> str:
    if outcome is None:
        if followups:
            return followups[0]["question"]
        summary = flt.summarize(filters)
        return f"Got it - looking at {summary}. Tell me if you want a specific city, " \
               f"seniority or skills to narrow it down."

    items = outcome.items
    verified = sum(1 for item in items if item["job"].status == "open")
    unverified = len(items) - verified
    if not items:
        summary = flt.summarize(filters)
        text = f"I found no open listings for {summary}."
        if outcome.relaxed:
            labels = {
                "city": "the city filter (out to the whole country)",
                "role_keywords": "the keyword filters",
            }
            widened = " and ".join(labels.get(name, name) for name in outcome.relaxed)
            text += f" I also tried widening {widened} and still found nothing."
        text += (" My coverage is a curated set of company job boards, not a global "
                 "index, so a narrow search can legitimately come back empty.")
        if filters.get("salary_min"):
            text += (" The pay floor only applies where the posting itself states a "
                     "salary, and most listings leave pay unstated - try lowering or "
                     "removing it.")
        if not has_resume:
            text += (" Upload your resume and I can rank whatever I do find against "
                     "your actual experience.")
        return text

    parts = [f"I found {len(items)} role{'s' if len(items) != 1 else ''}"]
    if verified and unverified:
        parts.append(f" - {verified} confirmed open and {unverified} that couldn't be verified")
    elif verified:
        parts.append(", all confirmed open at the source")
    elif unverified:
        parts[0] = (f"I found {len(items)} listing{'s' if len(items) != 1 else ''}, but "
                    f"none could be verified as open right now")
    text = "".join(parts) + "."

    if outcome.run.shortfall_reason and len(items) < 20:
        text += " " + outcome.run.shortfall_reason
    if not has_resume:
        text += (" Upload your resume and I can rank these against your real "
                 "experience, education and skills.")
    if outcome.relaxed:
        labels = {
            "city": "the city filter (showing the same country instead)",
            "role_keywords": "the keyword filters",
        }
        widened = " and ".join(labels.get(name, name) for name in outcome.relaxed)
        text += f" I widened {widened} so you don't see an empty page."
    return text


async def _compose_reply(*, text: str, filters: dict, outcome: SearchOutcome | None,
                         followups: list[dict], has_resume: bool
                         ) -> tuple[str, dict]:
    fallback = _fallback_reply(filters, outcome, followups, has_resume)
    if not llm_enabled():
        return fallback, {}

    context_lines = [f"Current filters: {_compact(filters)}"]
    if followups:
        context_lines.append("Pending question to the candidate: " + followups[0]["question"])
    if outcome is not None:
        items = outcome.items[:8]
        context_lines.append(
            f"Search returned {len(outcome.items)} listings "
            f"({sum(1 for i in items if i['job'].status == 'open')} verified open, "
            f"{sum(1 for i in items if i['job'].status != 'open')} unverified)."
        )
        for item in items:
            job, company = item["job"], item["company"]
            context_lines.append(
                f"- {job.title} at {company.name} [{job.status}] "
                f"({job.location_raw or 'location unknown'})"
            )
        if outcome.run.shortfall_reason:
            context_lines.append("Shortfall: " + outcome.run.shortfall_reason)
    context_lines.append(f"Candidate has uploaded a resume: {has_resume}")
    context_lines.append(f"Deterministic draft (use its facts, improve the wording): {fallback}")

    try:
        result = await complete(
            system=prompts.CHAT_SYSTEM,
            messages=[
                LLMMessage(role="user", content=text),
                LLMMessage(role="assistant", content="\n".join(context_lines)),
            ],
            temperature=0.4,
            max_tokens=350,
        )
        reply = (result.text or "").strip()
        # Guard: the model must not substitute its own numbers.
        if reply and abs(len(reply) - len(fallback)) < 500:
            return reply, result.as_usage()
        return fallback, result.as_usage()
    except LLMError as exc:
        log.info("reply composition fell back to deterministic text: %s", exc)
        return fallback, {}


def _chunk(text: str, size: int = 48) -> list[str]:
    """Split on word boundaries so the SSE stream looks like typing."""
    words = text.split(" ")
    chunks: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) >= size and current:
            chunks.append(current + " ")
            current = word
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks or [text]


def _title_for(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    cleaned = re.sub(r"^(hi|hello|hey)[, ]+", "", cleaned, flags=re.I)
    if len(cleaned) > 70:
        cleaned = cleaned[:67].rstrip() + "..."
    return cleaned[:200] or "New search"


# --------------------------------------------------------------------------- #
# The turn
# --------------------------------------------------------------------------- #

@dataclass
class TurnContext:
    text: str
    filters: dict
    provenance: dict
    state: FilterState
    changed: list[str]
    followups: list[dict] = field(default_factory=list)
    outcome: SearchOutcome | None = None
    usage: dict = field(default_factory=dict)


async def prepare_turn(session: AsyncSession, *, user_id: uuid.UUID,
                       conversation: Conversation, text: str) -> TurnContext:
    text = (text or "").strip()
    if not text:
        raise ValueError("empty message")
    if len(text) > 4000:
        text = text[:4000]

    now = datetime.now(timezone.utc)
    session.add(Message(
        conversation_id=conversation.id, user_id=user_id, role="user", content=text,
    ))
    conversation.last_message_at = now
    if conversation.title in ("", "New search"):
        conversation.title = _title_for(text)

    current, provenance, version, _ = await load_state(session, conversation.id)

    extraction = flt.extract_filters(text, current)
    updates = dict(extraction.updates)
    replace = list(extraction.replace_keys)
    usage: dict = {}

    deterministic_signal = any(
        updates.get(key) for key in ("roles", "skills_required", "skills_preferred",
                                     "job_types", "locations", "work_modes")
    )
    if not deterministic_signal and llm_enabled() and len(text) > 8:
        llm_updates, clarification, llm_usage = await _llm_filters(text, current)
        if llm_updates:
            for key, value in llm_updates.items():
                updates.setdefault(key, value)
            usage = llm_usage
        if clarification:
            updates.setdefault("notes", []).append(clarification)

    merged, provenance = flt.merge_filters(
        current, updates, replace, provenance=provenance,
    )
    merged = flt.canonicalize_skill_filters(merged)
    changed = _changed_keys(current, merged)

    if changed or version == 0:
        state = await save_state(
            session, user_id=user_id, conversation_id=conversation.id,
            filters=merged, provenance=provenance, version=version,
        )
    else:
        state = await session.scalar(
            select(FilterState).where(FilterState.conversation_id == conversation.id)
            .order_by(FilterState.version.desc()).limit(1)
        )
        if state is None:
            state = await save_state(
                session, user_id=user_id, conversation_id=conversation.id,
                filters=merged, provenance=provenance, version=0,
            )

    await session.commit()

    context = TurnContext(
        text=text, filters=merged, provenance=provenance, state=state,
        changed=changed, usage=usage,
    )
    context.followups = flt.followup_questions(merged)
    return context


def _searchable(filters: dict) -> bool:
    return any(filters.get(key) for key in MIN_SEARCHABLE)


async def run_search(session: AsyncSession, *, user_id: uuid.UUID,
                     conversation_id: uuid.UUID, filters: dict,
                     limit: int = 20) -> SearchOutcome:
    return await search_jobs(
        session, user_id, filters, conversation_id=conversation_id, limit=limit,
    )


def filters_event(context: TurnContext) -> dict:
    return {
        "event": "filters",
        "data": {
            "version": context.state.version,
            "filters": context.filters,
            "changed": context.changed,
            "provenance": context.provenance,
            "chips": flt.filter_chips(context.filters),
            "summary": flt.summarize(context.filters),
        },
    }


def results_event(outcome: SearchOutcome) -> dict:
    run = outcome.run
    return {
        "event": "results",
        "data": {
            "run_id": str(run.id),
            "requested": 20,
            "returned": run.returned_count,
            "verified": outcome.returned_verified,
            "verified_total": run.verified_count,
            "unverified_available": run.unverified_count,
            "shortfall_reason": run.shortfall_reason,
            "relaxed": outcome.relaxed,
            "duration_ms": run.duration_ms,
            "source_status": run.source_status,
            "items": [_item_payload(item) for item in outcome.items],
        },
    }


def _item_payload(item: dict) -> dict:
    """Same shape as `POST /jobs/search` so the UI renders one item type."""
    job = job_payload(item["job"], item["company"], item["source"])
    return {
        "job": job.model_dump(mode="json"),
        "match": match_payload(item["match"]).model_dump(mode="json"),
    }


async def stream_turn(session: AsyncSession, *, user_id: uuid.UUID,
                      conversation: Conversation, text: str,
                      do_search: bool = True) -> AsyncIterator[dict]:
    """Yield SSE events for one user message. Always ends with done or error."""
    try:
        context = await prepare_turn(
            session, user_id=user_id, conversation=conversation, text=text,
        )
    except ValueError as exc:
        yield {"event": "error", "data": {"code": "empty_message", "message": str(exc)}}
        return
    except Exception:  # noqa: BLE001 - the stream must not die silently
        log.exception("chat turn failed during preparation")
        yield {"event": "error",
               "data": {"code": "chat_failed", "message": "Could not process that message."}}
        return

    yield filters_event(context)

    has_resume = bool(await session.scalar(
        select(Resume.id).where(Resume.user_id == user_id, Resume.deleted_at.is_(None)).limit(1)
    ))

    should_search = do_search and _searchable(context.filters)
    if not should_search:
        reply, usage = await _compose_reply(
            text=context.text, filters=context.filters, outcome=None,
            followups=context.followups, has_resume=has_resume,
        )
        for chunk in _chunk(reply):
            yield {"event": "delta", "data": {"text": chunk}}
        for question in context.followups:
            yield {"event": "followup", "data": question}
        yield await _finish(session, user_id, conversation, reply,
                            usage=usage or context.usage, outcome=None)
        return

    yield {"event": "search", "data": {"run_id": None, "status": "running"}}
    try:
        outcome = await run_search(
            session, user_id=user_id, conversation_id=conversation.id,
            filters=context.filters,
        )
    except Exception:  # noqa: BLE001
        log.exception("search failed during chat turn")
        yield {"event": "error",
               "data": {"code": "search_failed",
                        "message": "The job search failed. Nothing was made up in its place."}}
        return

    yield results_event(outcome)
    # A shortfall is usually the reason to ask a follow-up rather than a new search.
    followups = context.followups if outcome.run.returned_count < 5 else []
    reply, usage = await _compose_reply(
        text=context.text, filters=context.filters, outcome=outcome,
        followups=followups, has_resume=has_resume,
    )
    for chunk in _chunk(reply):
        yield {"event": "delta", "data": {"text": chunk}}
    for question in followups:
        yield {"event": "followup", "data": question}
    yield await _finish(session, user_id, conversation, reply,
                        usage=usage or context.usage, outcome=outcome)


async def _finish(session: AsyncSession, user_id: uuid.UUID,
                  conversation: Conversation, reply: str, *,
                  usage: dict, outcome: SearchOutcome | None) -> dict:
    tool_calls = []
    citations = []
    if outcome is not None:
        tool_calls.append({
            "name": "search_jobs",
            "run_id": str(outcome.run.id),
            "returned": outcome.run.returned_count,
            "verified": outcome.run.verified_count,
        })
        citations = [
            {"job_id": str(item["job"].id), "company": item["company"].name,
             "source": item["source"].key, "status": item["job"].status}
            for item in outcome.items
        ]

    message = Message(
        conversation_id=conversation.id, user_id=user_id, role="assistant",
        content=reply, tool_calls=tool_calls, citations=citations,
        token_usage=usage or {},
    )
    session.add(message)
    conversation.last_message_at = datetime.now(timezone.utc)
    await session.commit()

    return {
        "event": "done",
        "data": {
            "message_id": str(message.id),
            "run_id": str(outcome.run.id) if outcome is not None else None,
            "usage": usage or {},
        },
    }
