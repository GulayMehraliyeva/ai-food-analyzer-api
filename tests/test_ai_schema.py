import json

import pytest

from app.ai.schema import parse_ai_response
from app.exceptions import AiSchemaError


def ok(**extra):
    return {"ingredients": [{"name": "Chicken  Breast", "grams": 150, "confidence": 0.9}], **extra}


def test_valid_answer_is_normalised():
    result = parse_ai_response(json.dumps(ok(title="Chicken lunch", mealType="lunch")))
    assert result.ingredients == [{"name": "chicken breast", "grams": 150, "confidence": 0.9}]
    assert result.title == "Chicken lunch" and result.meal_type == "lunch"
    assert not result.unknown


def test_markdown_fence_and_extra_text_are_tolerated():
    fenced = "```json\n" + json.dumps(ok()) + "\n```"
    assert parse_ai_response(fenced).ingredients[0]["name"] == "chicken breast"
    chatty = "Here is the result: " + json.dumps(ok()) + " Hope this helps!"
    assert parse_ai_response(chatty).ingredients[0]["name"] == "chicken breast"


def test_unknown_meal_is_a_valid_result():
    assert parse_ai_response('{"unknown": true, "ingredients": []}').unknown
    assert parse_ai_response({"ingredients": []}).unknown


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "not json at all",
        "[1, 2, 3]",
        '{"title": "x"}',
        '{"ingredients": "rice"}',
        '{"ingredients": ["rice"]}',
        '{"ingredients": [{"name": "rice", "grams": "100", "confidence": 0.5}]}',
        '{"ingredients": [{"name": "rice", "grams": 0, "confidence": 0.5}]}',
        '{"ingredients": [{"name": "rice", "grams": 5000, "confidence": 0.5}]}',
        '{"ingredients": [{"name": "rice", "grams": 100, "confidence": 1.5}]}',
        '{"ingredients": [{"name": "rice", "grams": true, "confidence": 0.5}]}',
        '{"ingredients": [{"name": "x", "grams": 100, "confidence": 0.5}]}',
        '{"ingredients": [{"grams": 100, "confidence": 0.5}]}',
    ],
)
def test_invalid_answers_raise_schema_error(raw):
    with pytest.raises(AiSchemaError):
        parse_ai_response(raw)


def test_duplicates_are_merged_and_list_is_capped_at_ten():
    dup = {"ingredients": [
        {"name": "rice", "grams": 100, "confidence": 0.5},
        {"name": "Rice", "grams": 50, "confidence": 0.9},
    ]}
    assert parse_ai_response(dup).ingredients == [{"name": "rice", "grams": 150, "confidence": 0.9}]
    many = {"ingredients": [{"name": f"food {i}", "grams": 10, "confidence": i / 20} for i in range(15)]}
    result = parse_ai_response(many)
    assert len(result.ingredients) == 10
    assert result.ingredients[0]["confidence"] == 14 / 20   # most confident kept first


def test_bad_title_and_meal_type_are_ignored_not_fatal():
    result = parse_ai_response(ok(title="x", mealType="brunch"))
    assert result.title is None and result.meal_type is None


def test_optional_per100g_estimate_is_read_and_bad_values_are_ignored():
    raw = {"ingredients": [
        {"name": "halloumi", "grams": 50, "confidence": 0.8, "per100g": {"calories": 320, "protein": 22, "carbs": 2, "fat": 25}},
        {"name": "tomato", "grams": 80, "confidence": 0.9, "per100g": {"calories": 5000, "protein": 1, "carbs": 1, "fat": 1}},
        {"name": "rice", "grams": 100, "confidence": 0.7},
    ]}
    analysis = parse_ai_response(raw)
    assert analysis.estimates == {"halloumi": (320.0, 22.0, 2.0, 25.0)}
    assert [i["name"] for i in analysis.ingredients] == ["tomato", "halloumi", "rice"]
