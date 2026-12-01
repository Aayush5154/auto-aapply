"""Provider-independent LLM interface.

Every provider returns text and (optionally) parsed JSON. Callers never trust
model output: structured results are validated by pydantic models in
``app.services.llm.router`` and by deterministic validators elsewhere.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(Exception):
    """Base class for provider failures. ``retryable`` drives the router."""

    retryable = False
    code = "llm_error"

    def __init__(self, message: str, *, retryable: bool | None = None,
                 code: str | None = None):
        super().__init__(message)
        if retryable is not None:
            self.retryable = retryable
        if code:
            self.code = code


class LLMUnavailable(LLMError):
    code = "llm_unavailable"


class LLMRateLimited(LLMError):
    code = "llm_rate_limited"
    retryable = True


class LLMBadResponse(LLMError):
    code = "llm_bad_response"
    retryable = True


@dataclass
class LLMMessage:
    role: str  # user | assistant
    content: str

    def as_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class LLMResult:
    text: str
    data: Any | None = None
    provider: str = ""
    model: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    latency_ms: int = 0
    finish_reason: str | None = None

    def as_usage(self) -> dict[str, Any]:
        return {"provider": self.provider, "model": self.model, **self.usage}


class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        json_mode: bool = False,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> LLMResult: ...


def extract_json(text: str) -> Any:
    """Parse JSON from a model reply that may be fenced or chatty."""
    text = (text or "").strip()
    if not text:
        raise LLMBadResponse("empty response")
    if text.startswith("```"):
        lines = [line for line in text.splitlines() if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Fall back to the first balanced object/array in the reply.
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMBadResponse("response was not valid JSON")


def elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
