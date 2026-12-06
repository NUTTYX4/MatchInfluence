import json

import httpx
import pytest

from app.services import llm


def _mock_gemini(monkeypatch, payload, *, status=200):
    requests = []

    def respond(request):
        requests.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]}
        }]})

    original_client = httpx.AsyncClient
    monkeypatch.setattr(llm.settings, "LLM_PROVIDER", "gemini", raising=False)
    monkeypatch.setattr(llm.settings, "LLM_MODEL_NAME", "gemini-3.5-flash-lite")
    monkeypatch.setattr(llm.settings, "GEMINI_API_KEY", "mock-key")
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: original_client(
        transport=httpx.MockTransport(respond), **kw
    ))
    return requests


@pytest.mark.asyncio
async def test_gemini_source_and_unstated_audience(monkeypatch):
    requests = _mock_gemini(monkeypatch, {
        "niche": "travel", "audience": "travel and lifestyle creators",
        "suggestions": {}, "budget": None, "target_reach": None,
    })
    result = await llm.analyze_brief_intent(
        "We want to promote a domestic travel experience using relevant travel and lifestyle creators."
    )
    assert result["source"] == "gemini"
    assert result["niche"] == "travel"
    assert result["audience"] is None
    assert result["budget"] is None and result["target_reach"] is None
    assert result["suggestions"]["audience"] == ["travel and lifestyle creators"]
    assert len(requests) == 1 and requests[0].url.host == "generativelanguage.googleapis.com"
    assert requests[0].headers["x-goog-api-key"] == "mock-key"
    assert json.loads(requests[0].content)["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "payload", "reason"), [
    (429, {}, "provider_error"),
    (200, {"budget": "50000"}, "invalid_response"),
    (200, {"budget": True}, "invalid_response"),
])
async def test_gemini_failure_is_labeled_and_not_retried(monkeypatch, status, payload, reason):
    requests = _mock_gemini(monkeypatch, payload, status=status)
    result = await llm.analyze_brief_intent("Budget INR 50,000 for gadgets.")
    assert result["source"] == "fallback" and result["reason"] == reason
    assert result["budget"] is None
    assert len(requests) == 1
