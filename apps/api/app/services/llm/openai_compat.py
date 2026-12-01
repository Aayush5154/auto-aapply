"""OpenAI-compatible chat completions.

Works with OpenAI, DeepSeek, Groq, OpenRouter, Together, vLLM and anything else
that implements ``POST /chat/completions``. Only the base URL and key change.
"""

from __future__ import annotations

import time

import httpx

from app.services.llm.base import (
    LLMBadResponse,
    LLMError,
    LLMMessage,
    LLMRateLimited,
    LLMResult,
    LLMUnavailable,
    elapsed_ms,
    extract_json,
)


class OpenAICompatProvider:
    def __init__(self, name: str, api_key: str, model: str, base_url: str,
                 timeout: float = 45.0):
        self.name = name
        self.api_key = api_key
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
        if not self.api_key:
            raise LLMUnavailable(f"{self.name}: API key is not configured")

        payload: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         *[m.as_dict() for m in messages]],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                )
        except httpx.TimeoutException as exc:
            raise LLMUnavailable(f"{self.name} timeout: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"{self.name} transport error: {exc}", retryable=True) from exc

        if response.status_code == 429:
            raise LLMRateLimited(f"{self.name} rate limit exceeded")
        if response.status_code in (500, 502, 503, 504):
            raise LLMUnavailable(f"{self.name} upstream {response.status_code}", retryable=True)
        if response.status_code != 200:
            raise LLMError(
                f"{self.name} rejected request ({response.status_code}): {response.text[:300]}",
                code="llm_bad_request",
            )

        body = response.json()
        choices = body.get("choices") or []
        if not choices:
            raise LLMBadResponse(f"{self.name} returned no choices")
        choice = choices[0]
        text = ((choice.get("message") or {}).get("content") or "").strip()
        if not text:
            raise LLMBadResponse(f"{self.name} returned an empty completion")

        raw_usage = body.get("usage") or {}
        usage = {
            "in": int(raw_usage.get("prompt_tokens") or 0),
            "out": int(raw_usage.get("completion_tokens") or 0),
        }
        data = extract_json(text) if json_mode else None
        return LLMResult(
            text=text, data=data, provider=self.name, model=self.model,
            usage=usage, latency_ms=elapsed_ms(started),
            finish_reason=choice.get("finish_reason"),
        )


def build(settings) -> OpenAICompatProvider | None:  # noqa: ANN001
    provider = settings.llm_provider
    if provider not in ("openai_compat", "openai", "deepseek", "groq", "openrouter"):
        return None
    key = settings.llm_api_key
    if not key:
        key = {
            "openai": settings.openai_api_key,
            "deepseek": settings.deepseek_api_key,
            "groq": settings.groq_api_key,
            "openrouter": settings.openrouter_api_key,
        }.get(provider, "")
    if not key:
        return None

    base = settings.llm_base_url or {
        "openai": "https://api.openai.com/v1",
        "openai_compat": "https://api.openai.com/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "groq": "https://api.groq.com/openai/v1",
        "openrouter": "https://openrouter.ai/api/v1",
    }.get(provider, "")
    if not base:
        return None

    model = settings.llm_model or "gpt-4o-mini"
    return OpenAICompatProvider(
        name=provider, api_key=key, model=model, base_url=base,
        timeout=float(settings.llm_timeout_seconds),
    )
