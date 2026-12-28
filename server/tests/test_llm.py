import asyncio
import json

import pytest
import requests

from server.agents.writer import write
from server.config import ProviderLimits, Settings
from server.llm import client as client_module
from server.llm import providers
from server.llm.client import LLMClient

FAST = {p: ProviderLimits(1, 0.0, failure_threshold=3) for p in ("groq", "gemini", "openai", "anthropic")}


def make_client(**kwargs):
    return LLMClient(Settings(
        api_keys={"groq": "g", "gemini": "m"}, models={"groq": "big", "gemini": "flash"},
        groq_stage_models={"planner": "small", "critic": "big", "writer": "small"}, provider_limits=FAST, **kwargs,
    ))


def test_fallback_order_then_circuit_breaker(monkeypatch):
    calls = []

    def fake(provider, key, model, prompt):
        calls.append((provider, model))
        if provider == "groq":
            raise ConnectionError("reset")
        return "{}"

    monkeypatch.setattr(client_module, "request_completion", fake)
    client = make_client()

    async def scenario():
        assert await client.complete("p", "planner") == ("{}", "gemini:flash")
        assert calls == [("groq", "small"), ("groq", "big"), ("gemini", "flash")]
        calls.clear()
        await client.complete("p", "planner")  # third consecutive failure opens the breaker
        assert calls == [("groq", "small"), ("gemini", "flash")]
        calls.clear()
        await client.complete("p", "planner")
        assert calls == [("gemini", "flash")]

    asyncio.run(scenario())


def test_all_providers_failing_returns_none(monkeypatch):
    def fail(*args):
        raise ConnectionError

    monkeypatch.setattr(client_module, "request_completion", fail)
    assert asyncio.run(make_client().complete("p", "critic")) == (None, "local fallback")


def test_unusable_output_moves_to_next_model_without_tripping_breaker(monkeypatch):
    def fake(provider, key, model, prompt):
        if model == "small":
            raise providers.TruncatedOutputError("cut off")
        return '{"abstract": "unfinis' if model == "big" else '{"ok": 1}'

    monkeypatch.setattr(client_module, "request_completion", fake)
    client = make_client()

    async def scenario():
        for _ in range(3):
            assert await client.complete("p", "planner") == ('{"ok": 1}', "gemini:flash")

    asyncio.run(scenario())
    assert not client._breakers["groq"].is_open


def test_rate_limits_use_a_free_model_and_wait_only_when_there_is_none(monkeypatch):
    calls, slept, free = [], [], {"big"}

    def fake(provider, key, model, prompt):
        calls.append(model)
        if model not in free:
            raise providers.RateLimitedError(20 if model == "small" else 7)
        return "{}"

    async def sleep(seconds):
        slept.append(seconds)
        free.add("small")

    monkeypatch.setattr(client_module, "request_completion", fake)
    monkeypatch.setattr(client_module.asyncio, "sleep", sleep)
    client = make_client()
    assert asyncio.run(client.complete("p", "planner")) == ("{}", "groq:big") and not slept
    calls.clear()
    free.clear()
    assert asyncio.run(client.complete("p", "planner")) == ("{}", "groq:small")
    assert calls == ["small", "big", "small"] and slept == [7]
    assert not client._breakers["groq"].is_open


def test_a_long_quota_moves_to_the_next_provider_without_waiting(monkeypatch):
    def fake(provider, key, model, prompt):
        if provider == "groq":
            raise providers.RateLimitedError(3_000)
        return "{}"

    monkeypatch.setattr(client_module, "request_completion", fake)
    assert asyncio.run(asyncio.wait_for(make_client().complete("p", "critic"), 2)) == ("{}", "gemini:flash")


@pytest.mark.parametrize("failures,expected", [(1, "groq:big"), (9, "gemini:flash")])
def test_invalid_json_is_asked_for_once_more(monkeypatch, failures, expected):
    calls = []

    def fake(provider, key, model, prompt):
        calls.append(model)
        if provider == "groq" and len(calls) <= failures:
            raise providers.InvalidOutputError("bad")
        return "{}"

    monkeypatch.setattr(client_module, "request_completion", fake)
    client = make_client()
    assert asyncio.run(client.complete("p", "critic")) == ("{}", expected)
    assert calls.count("big") == 2 and not client._breakers["groq"].is_open


def test_model_replies_are_not_retried_inside_the_http_client():
    """A rate limit has to reach the client at once, and broken JSON has to be recognised."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            seen.append(self.path)
            limited = self.path == "/limited"
            body = b"{}" if limited else b'{"error":{"code":"json_validate_failed"}}'
            self.send_response(429 if limited else 400)
            if limited:
                self.send_header("retry-after", "12.5")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    with pytest.raises(providers.RateLimitedError) as limited:
        providers._post(base + "/limited", {}, {})
    with pytest.raises(providers.InvalidOutputError):
        providers._post(base + "/broken", {}, {})
    server.shutdown()
    assert limited.value.wait == 12.5 and seen == ["/limited", "/broken"]


@pytest.mark.parametrize("winning_model", ["small", "big", "flash", None])
def test_writer_retries_json_that_cannot_produce_a_cited_report(monkeypatch, sources, winning_model):
    candidates = [("groq", "small"), ("groq", "big"), ("gemini", "flash")]
    calls = []

    def fake(provider, key, model, prompt):
        calls.append((provider, model))
        if model == "small" and model != winning_model:
            return json.dumps({"abstract": "A summary without findings."})
        citation = "s1" if model == winning_model else "s99"
        return json.dumps({"sections": [{"heading": "Finding", "body": f"Evidence [{citation}]."}]})

    monkeypatch.setattr(client_module, "request_completion", fake)
    client = make_client()
    written, provider = asyncio.run(write(client, "What does the evidence show?", sources))
    if winning_model is None:
        assert calls == candidates
        assert written is None and provider == "local fallback"
    else:
        winner = next(candidate for candidate in candidates if candidate[1] == winning_model)
        assert calls == candidates[:candidates.index(winner) + 1]
        assert provider == ":".join(winner)
        report, check = written
        assert report["sections"][0]["citation"] == "s1" and not check.invalid_ids
    assert not client._breakers["groq"].is_open


@pytest.mark.parametrize("provider,body", [
    ("groq", {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}),
    ("gemini", {"candidates": [{"finishReason": "MAX_TOKENS"}]}),
    ("anthropic", {"stop_reason": "max_tokens", "content": [{"text": "{"}]}),
])
def test_truncated_output_is_detected(monkeypatch, provider, body):
    monkeypatch.setattr(providers, "_post", lambda *args: body)
    with pytest.raises(providers.TruncatedOutputError):
        providers.request_completion(provider, "k", "m", "p")


def test_gemini_key_is_never_in_the_url(monkeypatch):
    seen = {}

    def post(url, json, headers, timeout):
        seen.update(url=url, headers=headers)
        response = requests.Response()
        response.status_code, response.url = 403, url
        return response

    monkeypatch.setattr(providers.llm_session, "post", post)
    with pytest.raises(requests.HTTPError) as error:
        providers.request_completion("gemini", "SECRET", "flash", "p")
    assert "SECRET" not in seen["url"] and "SECRET" not in str(error.value)
    assert seen["headers"]["x-goog-api-key"] == "SECRET"


def test_settings_repr_hides_keys():
    assert "SECRET" not in repr(Settings(api_keys={"groq": "SECRET"}, tavily_key="SECRET"))
