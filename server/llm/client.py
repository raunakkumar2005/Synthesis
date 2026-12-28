"""LLM client with ordered provider and model fallbacks."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any, TypeVar

from ..circuit import CircuitBreaker
from ..config import PROVIDERS, ProviderLimits, Settings
from .limits import RateLimiter
from .parsing import parse_json_object
from .providers import InvalidOutputError, RateLimitedError, TruncatedOutputError, request_completion

logger = logging.getLogger(__name__)
MAX_WAIT_SECONDS = 100.0  # per provider and request; a daily quota asks for far longer
MIN_WAIT_SECONDS = 1.0
LOCAL_FALLBACK = "local fallback"
T = TypeVar("T")


class LLMClient:
    """Tries the configured primary provider, then Gemini, then Groq."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        limits = {p: settings.provider_limits.get(p, ProviderLimits(2, 0.4)) for p in PROVIDERS}
        self._limiters = {p: RateLimiter(l.max_concurrent, l.min_interval) for p, l in limits.items()}
        self._breakers = {p: CircuitBreaker(l.failure_threshold, l.cooldown_seconds) for p, l in limits.items()}

    @property
    def configured(self) -> bool:
        return bool(self.provider_order)

    @property
    def provider_order(self) -> list[str]:
        """Every configured provider in the order tried, ignoring open breakers."""
        order = dict.fromkeys([self._settings.llm_provider, "gemini", "groq"])
        return [p for p in order if p in PROVIDERS and self._settings.api_keys.get(p)]

    def _models_for(self, provider: str, stage: str) -> list[str]:
        default = self._settings.models[provider]
        if provider != "groq":
            return [default]
        return list(dict.fromkeys([self._settings.groq_stage_models.get(stage, default), default]))

    async def complete(self, prompt: str, stage: str) -> tuple[str | None, str]:
        """Return JSON text and the provider that produced it."""
        return await self._complete(prompt, stage, lambda text, _: text)

    async def complete_validated(
        self, prompt: str, stage: str, validate: Callable[[dict[str, Any]], T | None],
    ) -> tuple[T | None, str]:
        """Return the first usable result. A validator returning None requests a fallback."""
        return await self._complete(prompt, stage, lambda _, raw: validate(raw))

    async def _complete(
        self, prompt: str, stage: str, accept: Callable[[str, dict[str, Any]], T | None],
    ) -> tuple[T | None, str]:
        for provider in self.provider_order:
            waited = 0.0
            while True:
                result, model, wait = await self._try_models(provider, prompt, stage, accept)
                if result is not None:
                    return result, f"{provider}:{model}"
                # Each model has its own quota, so wait only when every other one has been tried.
                if wait is None or waited + wait > MAX_WAIT_SECONDS:
                    break
                wait = max(wait, MIN_WAIT_SECONDS)
                logger.info("%s is rate limited, waiting %.0fs", provider, wait)
                await asyncio.sleep(wait)
                waited += wait
        return None, LOCAL_FALLBACK

    async def _try_models(
        self, provider: str, prompt: str, stage: str, accept: Callable[[str, dict[str, Any]], T | None],
    ) -> tuple[T | None, str, float | None]:
        """Ask each model once. Returns (result, model, seconds until a rate-limited model is free again)."""
        breaker = self._breakers[provider]
        waits = []
        for model in self._models_for(provider, stage):
            if breaker.is_open:
                logger.info("Skipping %s while it cools down", provider)
                break
            try:
                text = await self._request(provider, model, prompt)
            except RateLimitedError as exc:
                logger.info("%s (%s) is %s", provider, model, exc)
                waits.append(exc.wait)
                continue
            except (TruncatedOutputError, InvalidOutputError) as exc:
                logger.warning("%s (%s) gave no usable output, trying fallback: %s", provider, model, exc)
                breaker.record_success()  # the provider itself is healthy
                continue
            except Exception as exc:
                logger.warning("%s (%s) failed, trying fallback: %s", provider, model, exc)
                breaker.record_failure()
                continue
            breaker.record_success()
            raw = parse_json_object(text)
            if raw is None:
                logger.warning("%s (%s) did not return a JSON object for %s, trying fallback", provider, model, stage)
                continue
            result = accept(text, raw)
            if result is not None:
                return result, model, None
            logger.warning("%s (%s) returned unusable output for %s, trying fallback", provider, model, stage)
        return None, "", min(waits, default=None)

    async def _request(self, provider: str, model: str, prompt: str) -> str:
        """One completion, asking again once if the model wrote invalid JSON."""
        for last in (False, True):
            try:
                async with self._limiters[provider]:
                    return await asyncio.to_thread(request_completion, provider, self._settings.api_keys[provider], model, prompt)
            except InvalidOutputError:
                if last:
                    raise
                logger.info("%s (%s) wrote invalid JSON, asking again", provider, model)
        raise AssertionError("unreachable")
