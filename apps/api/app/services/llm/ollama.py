"""Local Ollama provider (no API key, no cost, fully offline)."""

from __future__ import annotations

import time

import httpx

from app.services.llm.base import (
    LLMBadResponse,
    LLMError,
    LLMMessage,
    LLMResult,
    LLMUnavailable,
    elapsed_ms,
    extract_json,
)


class OllamaProvider:
    name = "ollama"

    def __init__(self, model: str = "llama3.1", base_url: str = "http://127.0.0.1:11434",
                 timeout: float = 90.0):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        json_mode: bool = False,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> LLMResult:
        payload: dict = {
            "model": self.model,
            "stream": False,
            "messages": [{"role": "system", "content": system},
                         *[m.as_dict() for m in messages]],
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if json_mode:
            payload["format"] = "json"

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise LLMUnavailable(f"ollama timeout: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"ollama is not reachable: {exc}", retryable=True) from exc

        if response.status_code != 200:
            raise LLMError(f"ollama error ({response.status_code}): {response.text[:200]}",
                           code="llm_bad_request")

        body = response.json()
        text = ((body.get("message") or {}).get("content") or "").strip()
        if not text:
            raise LLMBadResponse("ollama returned an empty completion")

        usage = {
            "in": int(body.get("prompt_eval_count") or 0),
            "out": int(body.get("eval_count") or 0),
        }
        data = extract_json(text) if json_mode else None
        return LLMResult(
            text=text, data=data, provider=self.name, model=self.model,
            usage=usage, latency_ms=elapsed_ms(started),
        )


def build(settings) -> OllamaProvider | None:  # noqa: ANN001
    if settings.llm_provider != "ollama":
        return None
    return OllamaProvider(
        model=settings.llm_model or "llama3.1",
        base_url=settings.ollama_base_url or "http://127.0.0.1:11434",
        timeout=float(max(settings.llm_timeout_seconds, 90)),
    )
