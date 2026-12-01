"""Provider routing: one primary, ordered fallbacks, strict JSON validation."""

from __future__ import annotations

import json
import logging
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.services.llm import gemini, ollama, openai_compat
from app.services.llm.base import (
    LLMBadResponse,
    LLMError,
    LLMMessage,
    LLMProvider,
    LLMResult,
)

log = logging.getLogger(__name__)

SchemaT = TypeVar("SchemaT", bound=BaseModel)

_BUILDERS = {
    "gemini": gemini.build,
    "ollama": ollama.build,
    "openai_compat": openai_compat.build,
    "openai": openai_compat.build,
    "deepseek": openai_compat.build,
    "groq": openai_compat.build,
    "openrouter": openai_compat.build,
}


def available_providers() -> list[str]:
    return sorted(k for k in _BUILDERS if k != "none")


def build_chain() -> list[LLMProvider]:
    """Primary provider first, then configured fallbacks that have credentials."""
    names = [settings.llm_provider] + [
        name.strip() for name in (settings.llm_fallback_providers or "").split(",")
        if name.strip()
    ]
    chain: list[LLMProvider] = []
    seen: set[str] = set()
    for name in names:
        if name in seen or name in ("", "none"):
            continue
        seen.add(name)
        builder = _BUILDERS.get(name)
        if builder is None:
            continue
        try:
            provider = builder(settings)
        except Exception as exc:  # misconfiguration must not crash the app
            log.warning("llm provider %s failed to initialise: %s", name, exc)
            provider = None
        if provider is not None:
            chain.append(provider)
    return chain


def llm_enabled() -> bool:
    return bool(build_chain())


async def complete(
    *,
    system: str,
    messages: list[LLMMessage],
    json_mode: bool = False,
    temperature: float = 0.2,
    max_tokens: int = 1200,
) -> LLMResult:
    """Call the first provider that answers, honouring retryable failures."""
    chain = build_chain()
    if not chain:
        raise LLMError("no LLM provider configured", code="llm_disabled")

    last_error: Exception | None = None
    for provider in chain:
        attempts = 1 + (settings.llm_max_retries if settings.llm_max_retries > 0 else 0)
        for attempt in range(attempts):
            try:
                return await provider.complete(
                    system=system, messages=messages, json_mode=json_mode,
                    temperature=temperature, max_tokens=max_tokens,
                )
            except LLMError as exc:
                last_error = exc
                log.info("llm %s failed (attempt %s/%s): %s",
                         provider.name, attempt + 1, attempts, exc)
                if not exc.retryable:
                    break  # try the next provider instead of retrying this one
    raise LLMError(str(last_error or "all LLM providers failed"),
                   code=getattr(last_error, "code", "llm_unavailable"))


async def complete_json(
    *,
    system: str,
    messages: list[LLMMessage],
    schema: type[SchemaT],
    temperature: float = 0.1,
    max_tokens: int = 1200,
) -> tuple[SchemaT, LLMResult]:
    """Request JSON, validate it, and allow exactly one repair attempt."""
    result = await complete(
        system=system, messages=messages, json_mode=True,
        temperature=temperature, max_tokens=max_tokens,
    )
    try:
        return schema.model_validate(result.data), result
    except ValidationError as exc:
        log.info("llm JSON failed validation, asking for a repair: %s", exc)
        errors = exc.errors()[:5]

    repair_messages = messages + [
        LLMMessage(role="assistant", content=result.text[:4000]),
        LLMMessage(
            role="user",
            content=(
                "That response did not match the schema. Return ONLY valid JSON "
                "matching the schema. Errors:\n"
                + json.dumps(errors, default=str)
            ),
        ),
    ]
    try:
        repaired = await complete(
            system=system, messages=repair_messages, json_mode=True,
            temperature=0.0, max_tokens=max_tokens,
        )
        return schema.model_validate(repaired.data), repaired
    except (ValidationError, LLMBadResponse) as exc2:
        raise LLMBadResponse(f"LLM JSON could not be validated: {exc2}") from exc2


__all__ = [
    "available_providers", "build_chain", "complete", "complete_json", "llm_enabled",
]
