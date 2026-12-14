import asyncio

from app.ai.providers import (
    MockAiProvider,
    extract_gemini_text,
)
from app.ai.schema import parse_ai_response

GOOD = {"title": "Rice bowl", "ingredients": [{"name": "white rice", "grams": 200, "confidence": 0.9}]}


def run(coro):
    return asyncio.run(coro)


def test_extract_helpers_handle_normal_and_broken_payloads():
    gemini = {"candidates": [{"content": {"parts": [{"text": '{"a":'}, {"text": "1}"}]}}]}
    assert extract_gemini_text(gemini) == '{"a":1}'
    assert extract_gemini_text({"candidates": []}) == ""
    assert extract_gemini_text({}) == ""


def test_mock_provider_is_deterministic_and_schema_valid():
    provider = MockAiProvider()
    first = run(provider.analyze_image(b"photo-1", "image/jpeg"))
    assert first == run(provider.analyze_image(b"photo-1", "image/jpeg"))
    for i in range(40):   # every canned answer must pass the schema check
        parse_ai_response(run(provider.analyze_image(f"photo-{i}".encode(), "image/png")))
    assert any(parse_ai_response(run(provider.analyze_image(f"p{i}".encode(), "image/png"))).unknown for i in range(60))
