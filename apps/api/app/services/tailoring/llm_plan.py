"""Optional LLM proposal pass. Output is untrusted and always re-validated."""

from __future__ import annotations

import json
import logging

from pydantic import BaseModel, Field

from app.models.enums import EditType
from app.services.llm.base import LLMError, LLMMessage
from app.services.llm.prompts import REPLY_SYSTEM
from app.services.llm.router import complete_json, llm_enabled
from app.services.tailoring.ledger import is_editable_block, normalize_space
from app.services.tailoring.plan import Proposal

log = logging.getLogger(__name__)

_ALLOWED_TYPES = {edit_type.value for edit_type in EditType}


class LLMEdit(BaseModel):
    block_id: str
    before: str = ""
    after: str
    edit_type: str = EditType.rephrase.value
    rationale: str = ""
    job_keyword: str | None = None


class LLMPlanResponse(BaseModel):
    edits: list[LLMEdit] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


async def propose_with_llm(
    *,
    job_title: str,
    company: str,
    jd_text: str,
    jd_skills: set[str],
    blocks: list[dict],
    already_edited: set[str],
    max_blocks: int = 20,
) -> tuple[list[Proposal], list[str], dict]:
    if not llm_enabled():
        return [], [], {"used": False}

    candidates = [
        block for block in blocks
        if is_editable_block(block) and str(block.get("id")) not in already_edited
    ][:max_blocks]
    if not candidates:
        return [], [], {"used": False, "reason": "no editable blocks left"}

    payload = {
        "job": {"title": job_title, "company": company, "keywords": sorted(jd_skills)[:30]},
        "job_description_excerpt": (jd_text or "")[:4000],
        "blocks": [
            {
                "block_id": str(block.get("id")),
                "kind": str(block.get("kind") or "paragraph"),
                "text": str(block.get("text") or "")[:700],
            }
            for block in candidates
        ],
    }
    messages = [LLMMessage(
        role="user",
        content=(
            "Rewrite the following resume blocks to align with this job. Keep every fact, "
            "number, date, employer, institution and skill exactly as stated. Do not add any "
            "technology that is not already in the block. Keep each rewrite close to the "
            "original length (at most 25% longer). Return one edit per block, using the given "
            "block_id and the exact original text in \"before\".\n\n"
            + json.dumps(payload, ensure_ascii=False)
        ),
    )]

    try:
        response, meta = await complete_json(
            system=REPLY_SYSTEM, messages=messages, schema=LLMPlanResponse,
            temperature=0.2, max_tokens=3000,
        )
    except LLMError as exc:
        log.info("tailoring LLM unavailable: %s", exc)
        return [], [
            "The language model was unavailable, so only deterministic improvements "
            "(skill order, canonical spelling, filler removal) were proposed."
        ], {"used": False, "error": str(exc), "code": getattr(exc, "code", "llm_error")}

    by_id = {str(block.get("id")): block for block in candidates}
    proposals: list[Proposal] = []
    skipped = 0
    for edit in response.edits:
        block = by_id.get(edit.block_id)
        if block is None:
            skipped += 1
            continue
        actual = normalize_space(str(block.get("text") or ""))
        before = normalize_space(edit.before) if edit.before else actual
        after = normalize_space(edit.after)
        if not after or (before and before != actual):
            skipped += 1
            continue
        edit_type = edit.edit_type if edit.edit_type in _ALLOWED_TYPES else EditType.rephrase.value
        proposals.append(Proposal(
            block_id=edit.block_id,
            edit_type=edit_type,
            before=actual,
            after=after,
            rationale=(edit.rationale or "Aligned the wording with the posting.")[:400],
            job_keyword=edit.job_keyword,
            source="llm",
        ))

    notes = list(response.notes)[:6]
    if skipped:
        notes.append(f"{skipped} model suggestion(s) were skipped because they did not match a block.")
    return proposals, notes, {"used": True, **meta.as_usage()}
