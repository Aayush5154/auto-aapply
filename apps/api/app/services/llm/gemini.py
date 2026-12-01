"""Google Gemini (generativelanguage REST) provider."""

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

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash",
                 base_url: str = "", timeout: float = 45.0):
        self.api_key = api_key
        self.model = model
        self.base_url = (base_url or API_ROOT).rstrip("/")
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
            raise LLMUnavailable("GEMINI_API_KEY / LLM_API_KEY is not configured")

        contents = [
            {"role": "model" if m.role == "assistant" else "user",
             "parts": [{"text": m.content}]}
            for m in messages
        ]
        generation: dict = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
            "candidateCount": 1,
        }
        if json_mode:
            generation["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": generation,
        }
        url = f"{self.base_url}/models/{self.model}:generateContent"

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url, json=payload, headers={"x-goog-api-key": self.api_key}
                )
        except httpx.TimeoutException as exc:
            raise LLMUnavailable(f"gemini timeout: {exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"gemini transport error: {exc}", retryable=True) from exc

        if response.status_code == 429:
            raise LLMRateLimited("gemini rate limit / quota exceeded")
        if response.status_code in (500, 502, 503, 504):
            raise LLMUnavailable(f"gemini upstream {response.status_code}", retryable=True)
        if response.status_code != 200:
            detail = response.text[:300]
            raise LLMError(f"gemini rejected request ({response.status_code}): {detail}",
                           code="llm_bad_request")

        body = response.json()
        candidates = body.get("candidates") or []
        if not candidates:
            blocked = (body.get("promptFeedback") or {}).get("blockReason")
            raise LLMBadResponse(f"gemini returned no candidates (block={blocked})")

        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(part.get("text", "") for part in parts).strip()
        if not text:
            raise LLMBadResponse("gemini returned an empty completion")

        usage_meta = body.get("usageMetadata") or {}
        usage = {
            "in": int(usage_meta.get("promptTokenCount") or 0),
            "out": int(usage_meta.get("candidatesTokenCount") or 0),
        }
        data = None
        if json_mode:
            data = extract_json(text)
        return LLMResult(
            text=text, data=data, provider=self.name, model=self.model,
            usage=usage, latency_ms=elapsed_ms(started),
            finish_reason=candidate.get("finishReason"),
        )


def build(settings) -> GeminiProvider | None:  # noqa: ANN001
    key = settings.llm_api_key or settings.gemini_api_key
    if not key:
        return None
    return GeminiProvider(
        api_key=key,
        model=settings.llm_model or "gemini-2.5-flash",
        base_url=settings.llm_base_url,
        timeout=float(settings.llm_timeout_seconds),
    )
