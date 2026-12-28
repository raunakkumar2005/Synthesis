"""Wire formats for each LLM provider: one blocking function per API shape."""
from __future__ import annotations

from typing import Any

import requests

from ..net import llm_session

TIMEOUT_SECONDS = 60
# Set explicitly: provider defaults (2,048 on Groq) cut long reports off mid-JSON.
MAX_OUTPUT_TOKENS = 6000
TEMPERATURE = 0.2
DEFAULT_WAIT_SECONDS = 10.0  # when a provider does not say how long to wait
CHAT_COMPLETION_URLS = {
    "openai": "https://api.openai.com/v1/chat/completions",
    "groq": "https://api.groq.com/openai/v1/chat/completions",
}


class TruncatedOutputError(RuntimeError):
    """The model hit its output limit, so its JSON is incomplete."""


class RateLimitedError(RuntimeError):
    """The model's quota is used up for now."""

    def __init__(self, wait: float) -> None:
        super().__init__(f"rate limited for {wait:.0f}s")
        self.wait = wait


class InvalidOutputError(RuntimeError):
    """The provider refused the model's own output because it was not valid JSON. Asking again usually works."""


def _wait_seconds(response: requests.Response) -> float:
    try:
        return max(0.0, float(response.headers.get("retry-after", "")))
    except ValueError:
        return DEFAULT_WAIT_SECONDS


def _error_code(response: requests.Response) -> str:
    try:
        return str(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return ""


def _require_complete(reason: str | None, truncated: str) -> None:
    if reason == truncated:
        raise TruncatedOutputError(f"output exceeded {MAX_OUTPUT_TOKENS} tokens")


def _post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
    response = llm_session.post(url, json=payload, headers=headers, timeout=TIMEOUT_SECONDS)
    if response.status_code == 429:
        raise RateLimitedError(_wait_seconds(response))
    if response.status_code == 400 and _error_code(response) == "json_validate_failed":
        raise InvalidOutputError("the model wrote invalid JSON")
    if not response.ok:
        raise requests.HTTPError(f"HTTP {response.status_code}", response=response)
    return response.json()


def _gemini(key: str, model: str, prompt: str) -> str:
    # The key goes in a header: as a query parameter it would leak into logged
    # exception messages, which include the URL.
    result = _post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {
            "temperature": TEMPERATURE, "maxOutputTokens": MAX_OUTPUT_TOKENS, "responseMimeType": "application/json",
        }},
        {"x-goog-api-key": key},
    )
    candidate = result["candidates"][0]
    _require_complete(candidate.get("finishReason"), "MAX_TOKENS")
    return candidate["content"]["parts"][0]["text"]


def _anthropic(key: str, model: str, prompt: str) -> str:
    result = _post(
        "https://api.anthropic.com/v1/messages",
        {"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "temperature": TEMPERATURE, "messages": [{"role": "user", "content": prompt}]},
        {"x-api-key": key, "anthropic-version": "2023-06-01"},
    )
    _require_complete(result.get("stop_reason"), "max_tokens")
    return result["content"][0]["text"]


def _chat_completions(provider: str, key: str, model: str, prompt: str) -> str:
    headers = {"Authorization": f"Bearer {key}"}
    if provider == "groq":
        # Groq closes idle keep-alive sockets, so reusing one resets the connection.
        headers["Connection"] = "close"
    result = _post(
        CHAT_COMPLETION_URLS[provider],
        {
            "model": model, "temperature": TEMPERATURE, "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"}, "messages": [{"role": "user", "content": prompt}],
        },
        headers,
    )
    choice = result["choices"][0]
    _require_complete(choice.get("finish_reason"), "length")
    return choice["message"]["content"]


def request_completion(provider: str, key: str, model: str, prompt: str) -> str:
    if provider == "gemini":
        return _gemini(key, model, prompt)
    if provider == "anthropic":
        return _anthropic(key, model, prompt)
    return _chat_completions(provider, key, model, prompt)
