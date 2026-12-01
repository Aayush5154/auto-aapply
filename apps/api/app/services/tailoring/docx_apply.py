"""DOCX surgical patcher: change words, never styles or structure."""

from __future__ import annotations

import difflib
import hashlib
import io
import re
import zipfile
from typing import Any

from docx import Document

from app.services.resume.docx import iter_paragraphs
from app.services.tailoring.errors import TailoringIntegrityError
from app.services.tailoring.ledger import normalize_space

_PROTECTED_PREFIXES = (
    "word/styles.xml",
    "word/numbering.xml",
    "word/theme/",
    "word/media/",
    "word/fontTable.xml",
    "word/settings.xml",
    "word/header",
    "word/footer",
    "word/footnotes.xml",
    "word/endnotes.xml",
    "customXml/",
)
_SECTPR_RE = re.compile(r"<w:sectPr\b.*?</w:sectPr>", re.DOTALL)


def _zip_hashes(data: bytes) -> dict[str, str]:
    hashes: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name.startswith(_PROTECTED_PREFIXES):
                hashes[name] = hashlib.sha256(archive.read(name)).hexdigest()
    return hashes


def _sect_pr(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        try:
            document_xml = archive.read("word/document.xml").decode("utf-8", "ignore")
        except KeyError:
            return []
    return [re.sub(r"\s+", " ", match) for match in _SECTPR_RE.findall(document_xml)]


def _replace_text_preserving_runs(paragraph, after: str) -> None:  # noqa: ANN001
    """Rewrite a paragraph's text while every surviving character keeps its run.

    The changed span inherits the formatting of the run it replaced, so an inline
    bold word elsewhere in the sentence is untouched.
    """
    runs = paragraph.runs
    full = "".join(run.text or "" for run in runs)
    if not runs:
        paragraph.add_run(after)
        return
    if not full.strip():
        runs[0].text = after
        return

    char_run: list[int] = []
    for index, run in enumerate(runs):
        char_run.extend([index] * len(run.text or ""))

    matcher = difflib.SequenceMatcher(None, full, after, autojunk=False)
    rebuilt: list[list[str]] = [[] for _ in runs]
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for position in range(i1, i2):
                run_index = char_run[position] if position < len(char_run) else len(runs) - 1
                rebuilt[run_index].append(full[position])
        elif tag in ("replace", "insert"):
            run_index = char_run[i1] if i1 < len(char_run) else len(runs) - 1
            rebuilt[run_index].append(after[j1:j2])
        # delete: characters simply disappear with their run

    for run, chars in zip(runs, rebuilt, strict=False):
        run.text = "".join(chars)


def apply_docx_edits(original: bytes, edits: list[dict[str, Any]]) -> tuple[bytes, dict]:
    document = Document(io.BytesIO(original))
    paragraphs = {block_id: paragraph for block_id, paragraph, _, _ in iter_paragraphs(document)}

    applied: list[str] = []
    failed: list[dict] = []

    for edit in edits:
        block_id = str(edit.get("block_id"))
        paragraph = paragraphs.get(block_id)
        if paragraph is None:
            failed.append({"block_id": block_id, "reason": "This section could not be located."})
            continue

        before = normalize_space(str(edit.get("before") or ""))
        after = normalize_space(str(edit.get("after") or ""))
        actual = normalize_space(paragraph.text)
        if actual != before:
            failed.append({
                "block_id": block_id,
                "reason": "The section text no longer matches the plan; it was left untouched.",
            })
            continue
        joined = "".join(run.text or "" for run in paragraph.runs)
        if normalize_space(joined) != actual:
            failed.append({
                "block_id": block_id,
                "reason": (
                    "This section contains hyperlinks or fields that cannot be rewritten "
                    "without losing formatting."
                ),
            })
            continue

        _replace_text_preserving_runs(paragraph, after)
        if normalize_space(paragraph.text) != after:
            raise TailoringIntegrityError(
                "The document could not be patched cleanly; the original was left untouched.",
                details={"block_id": block_id},
            )
        applied.append(block_id)

    buffer = io.BytesIO()
    document.save(buffer)
    patched = buffer.getvalue()

    before_hashes = _zip_hashes(original)
    after_hashes = _zip_hashes(patched)
    changed = sorted(
        name for name, digest in before_hashes.items()
        if after_hashes.get(name) != digest
    )
    if before_hashes != after_hashes or _sect_pr(original) != _sect_pr(patched):
        raise TailoringIntegrityError(
            "A protected part of the document changed during patching; nothing was saved.",
            details={"changed_parts": changed},
        )

    report = {
        "strategy": "docx_surgical",
        "applied": applied,
        "failed": failed,
        "integrity": "ok",
        "unchanged_protected_parts": len(before_hashes),
    }
    return patched, report
