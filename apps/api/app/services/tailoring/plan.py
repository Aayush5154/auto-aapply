"""Deterministic edit proposals plus the optional LLM proposal pass.

The deterministic pass can only do things that are safe by construction:
canonical skill spelling, skill ordering inside an existing list, and removing
filler phrases. Deeper rewriting is delegated to the LLM and then filtered by
the ledger validator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.models.enums import EditType
from app.services.skills import extract_skills
from app.services.tailoring.ledger import (
    FactLedger,
    is_editable_block,
    normalize_space,
    validate_edit,
)

_SPLIT_RE = re.compile(r"\s*[,;|•·]\s*")
_SEPARATOR_RE = re.compile(r"\s*([,;|•·])\s*")
_FILLER_RE = re.compile(
    r"^(?:responsible for|worked on|helped (?:to |with )?|involved in|duties included|"
    r"assisted with|tasked with)\s+",
    re.IGNORECASE,
)


@dataclass
class Proposal:
    block_id: str
    edit_type: str
    before: str
    after: str
    rationale: str
    job_keyword: str | None = None
    source: str = "deterministic"


@dataclass
class BlockedEdit:
    block_id: str
    edit_type: str
    before: str
    after: str
    reason: str
    job_keyword: str | None = None


@dataclass
class PlanResult:
    proposals: list[Proposal] = field(default_factory=list)
    blocked: list[BlockedEdit] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    source: str = "deterministic"
    model_meta: dict = field(default_factory=dict)

    @property
    def changed_blocks(self) -> set[str]:
        return {proposal.block_id for proposal in self.proposals}


def _align_aliases(text: str, jd_skills: set[str]) -> tuple[str, list[str]]:
    hits = extract_skills(text)
    aligned: list[str] = []
    result = text
    for hit in reversed(hits):
        if hit.canonical not in jd_skills:
            continue
        segment = result[hit.start:hit.end]
        if segment.lower() == hit.canonical.lower():
            continue
        result = result[:hit.start] + hit.canonical + result[hit.end:]
        aligned.append(hit.canonical)
    return result, sorted(set(aligned))


def _skill_items(text: str) -> tuple[list[str], str] | None:
    if len(text) > 240 or "(" in text or ")" in text:
        return None
    items = [item.strip() for item in _SPLIT_RE.split(text) if item.strip()]
    if len(items) < 2 or len(items) > 24:
        return None
    skill_items = sum(1 for item in items if extract_skills(item))
    if skill_items < max(2, len(items) // 2):
        return None
    separator = _SEPARATOR_RE.search(text)
    return items, separator.group(1) if separator else ","


def _reorder_skills(text: str, jd_skills: set[str]) -> tuple[str, bool]:
    parsed = _skill_items(text)
    if parsed is None:
        return text, False
    items, separator = parsed

    def key(item: str) -> int:
        canonical = {hit.canonical for hit in extract_skills(item)}
        return 0 if canonical & jd_skills else 1

    ordered = sorted(items, key=key)
    if ordered == items:
        return text, False
    return f"{separator} ".join(ordered), True


def _strip_filler(text: str) -> tuple[str, bool]:
    match = _FILLER_RE.match(text)
    if not match:
        return text, False
    remainder = text[match.end():]
    if not remainder:
        return text, False
    return remainder[0].upper() + remainder[1:], True


def deterministic_candidates(blocks: list[dict], jd_skills: set[str]) -> list[Proposal]:
    proposals: list[Proposal] = []
    for block in blocks:
        if not is_editable_block(block):
            continue
        before = normalize_space(str(block.get("text") or ""))
        if not before:
            continue

        after, aligned = _align_aliases(before, jd_skills)
        after, reordered = _reorder_skills(after, jd_skills)
        after, cleaned = _strip_filler(after)
        after = normalize_space(after)
        if after == before:
            continue

        if reordered:
            edit_type = EditType.reorder.value
            rationale = "Reordered existing skills so the ones this posting asks for come first."
        elif cleaned:
            edit_type = EditType.ats_cleanup.value
            rationale = "Removed filler wording while keeping the same facts."
        else:
            edit_type = EditType.keyword_align.value
            rationale = "Used the posting's spelling for a technology already on your resume."
        proposals.append(
            Proposal(
                block_id=str(block.get("id") or ""),
                edit_type=edit_type,
                before=before,
                after=after,
                rationale=rationale,
                job_keyword=aligned[0] if aligned else None,
            )
        )
    return proposals


def validate_candidates(
    candidates: list[Proposal],
    blocks_by_id: dict[str, dict],
    ledger: FactLedger,
) -> tuple[list[Proposal], list[BlockedEdit]]:
    valid: list[Proposal] = []
    blocked: list[BlockedEdit] = []
    seen: set[str] = set()
    for proposal in candidates:
        if proposal.block_id in seen:
            continue
        seen.add(proposal.block_id)
        block = blocks_by_id.get(proposal.block_id)
        if block is None:
            blocked.append(BlockedEdit(
                proposal.block_id, proposal.edit_type, proposal.before, proposal.after,
                "The referenced section could not be found in the stored document.",
                proposal.job_keyword,
            ))
            continue
        actual = normalize_space(str(block.get("text") or ""))
        if actual != proposal.before:
            blocked.append(BlockedEdit(
                proposal.block_id, proposal.edit_type, proposal.before, proposal.after,
                "The document text changed since this plan was made, so this edit was skipped.",
                proposal.job_keyword,
            ))
            continue
        result = validate_edit(proposal.before, proposal.after, block=block, ledger=ledger)
        if result.ok:
            valid.append(proposal)
        else:
            blocked.append(BlockedEdit(
                proposal.block_id, proposal.edit_type, proposal.before, proposal.after,
                " ".join(result.reasons), proposal.job_keyword,
            ))
    return valid, blocked


def gaps_for(ledger: FactLedger, jd_skills: set[str]) -> list[str]:
    return sorted(skill for skill in jd_skills if skill not in ledger.skills)


def merge_plans(
    *,
    deterministic: list[Proposal],
    llm_proposals: list[Proposal],
    blocks_by_id: dict[str, dict],
    ledger: FactLedger,
    notes: list[str],
    gaps: list[str],
    llm_meta: dict,
) -> PlanResult:
    used = {proposal.block_id for proposal in deterministic}
    combined = list(deterministic)
    combined.extend(proposal for proposal in llm_proposals if proposal.block_id not in used)
    valid, blocked = validate_candidates(combined, blocks_by_id, ledger)
    source = "deterministic+llm" if any(p.source == "llm" for p in valid) else "deterministic"
    return PlanResult(
        proposals=valid,
        blocked=blocked,
        notes=notes,
        gaps=gaps,
        source=source,
        model_meta=llm_meta,
    )


def blocks_map(blocks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(block.get("id")): block for block in blocks if block.get("id")}
