"""HTTP providers tested against httpx's in-memory transport (no network). Skipped if httpx is missing."""

import asyncio
import json

import pytest

from app.ai.providers import GeminiProvider
from app.ai.schema import parse_ai_response
from app.exceptions import AiProviderError, NutritionUnavailable
from app.nutrition_service import UsdaNutritionProvider

httpx = pytest.importorskip("httpx")

GOOD = {"title": "Rice bowl", "ingredients": [{"name": "white rice", "grams": 200, "confidence": 0.9}]}


def run(coro):
    return asyncio.run(coro)

def client_for(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_gemini_request_and_response():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}]})

    provider = GeminiProvider("secret-key", "gemini-3.8-flash", client=client_for(handler))
    text = run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))
    assert parse_ai_response(text).ingredients[0]["name"] == "white rice"
    assert seen["url"].endswith("/models/gemini-3.8-flash:generateContent")
    assert seen["key"] == "secret-key"
    parts = seen["body"]["contents"][0]["parts"]
    assert parts[1]["inlineData"]["mimeType"] == "image/jpeg"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


def test_provider_errors_never_leak_the_api_key():
    def handler(request):
        return httpx.Response(401, json={"error": "bad key secret-key"})

    provider = GeminiProvider("secret-key", "m", client=client_for(handler))
    with pytest.raises(AiProviderError) as error:
        run(provider.analyze_image(b"x", "image/jpeg"))
    assert "401" in str(error.value) and "secret-key" not in str(error.value)


def test_missing_key_and_timeouts_raise_provider_error():
    with pytest.raises(AiProviderError):
        run(GeminiProvider(None, "m").analyze_image(b"x", "image/jpeg"))

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(AiProviderError) as error:
        run(GeminiProvider("k", "m", client=client_for(slow), rounds=1).analyze_image(b"x", "image/jpeg"))
    assert "timed out" in str(error.value)


def test_usda_provider_success_rate_limit_header_and_failures():
    from app.monitoring import Monitor

    monitor = Monitor()
    payload = {"foods": [{"description": "Rice, white, cooked", "foodNutrients": [{"nutrientNumber": "208", "unitName": "KCAL", "value": 130}, {"nutrientId": 1003, "value": 2.7}, {"nutrientId": 1005, "value": 28.2}, {"nutrientId": 1004, "value": 0.3}]}]}

    def ok(request):
        assert json.loads(request.content)["query"] == "white rice cooked"
        assert json.loads(request.content)["dataType"] == ["Foundation", "SR Legacy", "Survey (FNDDS)"]
        assert request.headers["x-api-key"] == "key" and "api_key" not in str(request.url)
        return httpx.Response(200, json=payload, headers={"X-RateLimit-Remaining": "42"})

    provider = UsdaNutritionProvider("key", monitor=monitor, client=client_for(ok))
    assert run(provider.fetch("White Rice")) == (130.0, 2.7, 28.2, 0.3)
    assert monitor.snapshot()["usda_calls"] == 1
    assert any(a.rule == "usda_rate_limit" for a in monitor.evaluate())

    def limited(request):
        return httpx.Response(429)

    with pytest.raises(NutritionUnavailable) as error:
        run(UsdaNutritionProvider("key", monitor=monitor, client=client_for(limited)).fetch("egg"))
    assert error.value.rate_limited is True
    assert monitor.snapshot()["usda_failures"] == 1

    def broken(request):
        return httpx.Response(500)

    with pytest.raises(NutritionUnavailable) as error:
        run(UsdaNutritionProvider("key", monitor=monitor, client=client_for(broken)).fetch("egg"))
    assert error.value.rate_limited is False

    with pytest.raises(NutritionUnavailable):
        run(UsdaNutritionProvider(None, monitor=monitor).fetch("egg"))


def test_gemini_falls_back_to_next_model_when_overloaded():
    tried = []

    def handler(request):
        model = request.url.path.split("/models/")[1].split(":")[0]
        tried.append(model)
        if model == "busy-model":
            return httpx.Response(503, json={"error": {"message": "This model is currently experiencing high demand."}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}]})

    provider = GeminiProvider("k", "busy-model", client=client_for(handler), fallback_models=("busy-model", "backup-model"), retry_delay=0)
    text = run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))
    assert parse_ai_response(text).title == "Rice bowl"
    assert tried == ["busy-model", "backup-model"]


def test_gemini_does_not_fall_back_on_bad_key_and_reports_reason():
    tried = []

    def handler(request):
        tried.append(request.url.path)
        return httpx.Response(400, json={"error": {"message": "API key not valid."}})

    provider = GeminiProvider("k", "m1", client=client_for(handler), fallback_models=("m2",))
    with pytest.raises(AiProviderError) as info:
        run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))
    assert len(tried) == 1
    assert "HTTP 400" in str(info.value) and "API key not valid" in str(info.value)


def test_gemini_all_models_overloaded_raises_provider_error():
    def handler(request):
        return httpx.Response(503, json={"error": {"message": "high demand"}})

    provider = GeminiProvider("k", "m1", client=client_for(handler), fallback_models=("m2",), retry_delay=0)
    with pytest.raises(AiProviderError):
        run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))


def test_gemini_skips_models_that_are_no_longer_available():
    tried = []

    def handler(request):
        model = request.url.path.split("/models/")[1].split(":")[0]
        tried.append(model)
        if model == "old-model":
            return httpx.Response(404, json={"error": {"message": "This model is no longer available to new users."}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}]})

    provider = GeminiProvider("k", "old-model", client=client_for(handler), fallback_models=("new-model",), retry_delay=0)
    assert parse_ai_response(run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))).title == "Rice bowl"
    assert tried == ["old-model", "new-model"]


def test_gemini_tries_next_model_after_a_timeout():
    tried = []

    def handler(request):
        model = request.url.path.split("/models/")[1].split(":")[0]
        tried.append(model)
        if model == "slow-model":
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(GOOD)}]}}]})

    provider = GeminiProvider("k", "slow-model", client=client_for(handler), fallback_models=("fast-model",), retry_delay=0)
    assert parse_ai_response(run(provider.analyze_image(b"\xff\xd8\xff", "image/jpeg"))).title == "Rice bowl"
    assert tried == ["slow-model", "fast-model"]
