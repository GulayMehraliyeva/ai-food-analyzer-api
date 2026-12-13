# name: (kcal, protein g, carbohydrates g, fat g) per 100 g
NUTRITION_PER_100G = {
    "apple": (52, 0.3, 13.8, 0.2),
    "avocado": (160, 2.0, 8.5, 14.7),
    "banana": (89, 1.1, 22.8, 0.3),
    "beef": (250, 26.0, 0.0, 15.0),
    "bread": (247, 13.0, 41.0, 3.4),
    "broccoli": (34, 2.8, 6.6, 0.4),
    "cheddar cheese": (403, 24.9, 1.3, 33.1),
    "chicken breast": (165, 31.0, 0.0, 3.6),
    "cucumber": (15, 0.7, 3.6, 0.1),
    "egg": (155, 12.6, 1.1, 10.6),
    "feta cheese": (264, 14.2, 3.9, 21.3),
    "greek yogurt": (59, 10.2, 3.6, 0.4),
    "lentils": (116, 9.0, 20.1, 0.4),
    "lettuce": (15, 1.4, 2.9, 0.2),
    "milk": (61, 3.2, 4.8, 3.3),
    "oats": (389, 16.9, 66.3, 6.9),
    "olive oil": (884, 0.0, 0.0, 100.0),
    "pasta": (131, 5.0, 25.0, 1.1),
    "potato": (87, 1.9, 20.1, 0.1),
    "salmon": (208, 20.4, 0.0, 13.4),
    "tomato": (18, 0.9, 3.9, 0.2),
    "white rice": (130, 2.7, 28.2, 0.3),
}

SUPPORTED_INGREDIENTS = sorted(NUTRITION_PER_100G)


class AiEstimate(tuple):
    """Per-100 g facts (kcal, protein, carbs, fat) estimated by the AI because USDA had no record. Behaves like a tuple."""


class UsdaFacts(tuple):
    """Validated nutrition snapshot with source identity."""
    def __new__(cls, values, fdc_id=None, description=None, data_type=None, score=None):
        obj = super().__new__(cls, values)
        obj.fdc_id, obj.description, obj.data_type, obj.score = fdc_id, description, data_type, score
        return obj


def normalize_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def is_known_ingredient(name: str) -> bool:
    return normalize_name(name) in NUTRITION_PER_100G


def ingredient_nutrition(name: str, grams: float, per_100g: tuple | None = None) -> dict:
    """Scale per-100 g facts to `grams`. Uses the built-in table when `per_100g` is not given."""
    kcal, protein, carbs, fat = per_100g if per_100g is not None else NUTRITION_PER_100G[normalize_name(name)]
    factor = grams / 100
    return {
        "calories": round(kcal * factor, 1),
        "protein": round(protein * factor, 1),
        "carbs": round(carbs * factor, 1),
        "fat": round(fat * factor, 1),
    }


def analyze_ingredients(ingredients: list[dict], facts: dict | None = None) -> tuple[list[dict], dict, str]:
    """Return (ingredients with nutrition, meal totals, status).

    `facts` maps a normalised ingredient name to its (kcal, protein, carbs, fat) per 100 g, as
    returned by the nutrition service (USDA FoodData Central, FR-03). Without it the built-in
    mock table is used.

    An empty ingredient list means the AI could not recognise the meal, so the
    status is "unknown" and all totals are 0 (FR-05).
    """
    enriched = []
    totals = {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0}
    for item in ingredients:
        name = normalize_name(item["name"])
        per_100g = facts[name] if facts is not None else None
        values = ingredient_nutrition(name, item["grams"], per_100g)
        entry = {"name": name, "grams": item["grams"], "confidence": item["confidence"], **values}
        for field in ("preparation", "portionUncertainty"):
            if field in item:
                entry[field] = item[field]
        if isinstance(per_100g, AiEstimate):
            entry["source"] = "ai-estimate"     # shown as "AI estimate" in the UI; USDA had no record
        if isinstance(per_100g, UsdaFacts):
            entry.update(source="usda", fdcId=per_100g.fdc_id, matchedDescription=per_100g.description,
                         dataType=per_100g.data_type, matchScore=per_100g.score)
        if isinstance(per_100g, (UsdaFacts, AiEstimate)):
            entry["per100g"] = dict(zip(("calories", "protein", "carbs", "fat"), per_100g))
        enriched.append(entry)
        for key in totals:
            totals[key] += values[key]
    totals = {key: round(value, 1) for key, value in totals.items()}
    status = "analyzed" if enriched else "unknown"
    return enriched, totals, status
