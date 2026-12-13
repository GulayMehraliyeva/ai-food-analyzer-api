"""Validation of the vision-language model's answer against a fixed schema (FR-02, FR-05).

Expected JSON:

    {"title": "Chicken rice bowl",            # optional, 3-100 characters
     "mealType": "lunch",                      # optional: breakfast | lunch | dinner | snack
     "ingredients": [{"name": "white rice", "grams": 200, "confidence": 0.9}, ...]}

An empty `ingredients` list (or `"unknown": true`) means the model could not identify the meal (FR-05).
Anything else that does not match raises AiSchemaError and never crashes the request.
"""

import json
import re
from dataclasses import dataclass, field

from app.exceptions import AiSchemaError
from app.limits import (
    INGREDIENT_NAME_MAX,
    INGREDIENT_NAME_MIN,
    MAX_GRAMS,
    MAX_INGREDIENTS,
    MEAL_TYPES,
    TITLE_MAX,
    TITLE_MIN,
)


@dataclass
class AiAnalysis:
    ingredients: list = field(default_factory=list)   # [{"name", "grams", "confidence"}]
    title: str | None = None
    meal_type: str | None = None
    estimates: dict = field(default_factory=dict)      # {name: (kcal, protein, carbs, fat) per 100 g}, optional AI estimate

    @property
    def unknown(self) -> bool:
        return not self.ingredients


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _extract_json(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        raise AiSchemaError("The AI answer was empty.")
    text = _FENCE.sub("", raw.strip())
    try:
        data = json.loads(text)
    except ValueError:
        # Models sometimes add a sentence around the JSON: take the outermost braces.
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise AiSchemaError("The AI answer is not valid JSON.") from None
        try:
            data = json.loads(text[start : end + 1])
        except ValueError:
            raise AiSchemaError("The AI answer is not valid JSON.") from None
    if not isinstance(data, dict):
        raise AiSchemaError("The AI answer must be a JSON object.")
    return data


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _read_estimate(value):
    """Optional {"calories","protein","carbs","fat"} per 100 g. Anything implausible is ignored (never an error)."""
    if not isinstance(value, dict):
        return None
    numbers = [value.get(key) for key in ("calories", "protein", "carbs", "fat")]
    if not all(_is_number(n) and n >= 0 for n in numbers):
        return None
    kcal, protein, carbs, fat = (float(n) for n in numbers)
    if kcal > 900 or any(n > 100 for n in (protein, carbs, fat)) or protein + carbs + fat > 105:
        return None
    return (kcal, protein, carbs, fat)


def parse_ai_response(raw) -> AiAnalysis:
    """Validate the model output. Returns AiAnalysis (possibly unknown) or raises AiSchemaError."""
    data = _extract_json(raw)

    if data.get("unknown") is True:
        return AiAnalysis()

    items = data.get("ingredients")
    if items is None:
        raise AiSchemaError("The AI answer has no 'ingredients' field.")
    if not isinstance(items, list):
        raise AiSchemaError("'ingredients' must be an array.")

    merged: dict[str, dict] = {}
    estimates: dict[str, tuple] = {}
    for index, item in enumerate(items):
        where = f"ingredients[{index}]"
        if not isinstance(item, dict):
            raise AiSchemaError(f"{where} must be an object.")
        name, grams, confidence = item.get("name"), item.get("grams"), item.get("confidence")
        if not isinstance(name, str):
            raise AiSchemaError(f"{where}.name must be a string.")
        name = " ".join(name.strip().lower().split())
        if not (INGREDIENT_NAME_MIN <= len(name) <= INGREDIENT_NAME_MAX):
            raise AiSchemaError(f"{where}.name must have {INGREDIENT_NAME_MIN}-{INGREDIENT_NAME_MAX} characters.")
        if not _is_number(grams) or not (0 < grams <= MAX_GRAMS):
            raise AiSchemaError(f"{where}.grams must be a number greater than 0 and at most {MAX_GRAMS}.")
        if not _is_number(confidence) or not (0 <= confidence <= 1):
            raise AiSchemaError(f"{where}.confidence must be a number between 0 and 1.")

        prep = item.get("preparation")
        states = {"raw", "cooked", "grilled", "roasted", "fried", "steamed", "boiled", "baked", "dry", "dried", "broiled", "uncooked"}
        if isinstance(prep, str) and prep in states and not (set(re.findall(r"[a-z]+", name)) & states):
            canonical = f"{prep} {name}"
            if len(canonical) <= INGREDIENT_NAME_MAX:
                name = canonical
        estimate = _read_estimate(item.get("per100g"))
        if estimate is not None:
            estimates.setdefault(name, estimate)

        if name in merged:   # the same ingredient listed twice: combine it
            merged[name]["grams"] = min(MAX_GRAMS, merged[name]["grams"] + grams)
            merged[name]["confidence"] = max(merged[name]["confidence"], confidence)
        else:
            merged[name] = {"name": name, "grams": grams, "confidence": confidence}
            prep = item.get("preparation")
            uncertainty = item.get("portionUncertainty")
            if isinstance(prep, str) and prep in ("raw", "cooked", "grilled", "roasted", "fried", "steamed", "boiled", "baked", "dry", "unknown"):
                merged[name]["preparation"] = prep
            if isinstance(uncertainty, str) and uncertainty in ("low", "medium", "high"):
                merged[name]["portionUncertainty"] = uncertainty

    ingredients = sorted(merged.values(), key=lambda i: i["confidence"], reverse=True)[:MAX_INGREDIENTS]

    title = data.get("title")
    if not isinstance(title, str) or not (TITLE_MIN <= len(title.strip()) <= TITLE_MAX):
        title = None
    else:
        title = title.strip()
    meal_type = data.get("mealType")
    if meal_type not in MEAL_TYPES:
        meal_type = None

    kept = {i["name"] for i in ingredients}
    return AiAnalysis(
        ingredients=ingredients, title=title, meal_type=meal_type,
        estimates={name: value for name, value in estimates.items() if name in kept},
    )
