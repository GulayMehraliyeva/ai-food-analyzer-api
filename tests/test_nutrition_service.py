import asyncio

import pytest

from app.exceptions import NutritionNotFound, NutritionUnavailable
from app.nutrition_service import MockNutritionProvider, NutritionService, parse_usda_search


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class CountingProvider:
    name = "counting"

    def __init__(self, table=None, fail=None):
        self.table = table if table is not None else {"egg": (155, 12.6, 1.1, 10.6), "rice": (130, 2.7, 28.2, 0.3)}
        self.fail = fail
        self.calls = []

    async def fetch(self, name):
        self.calls.append(name)
        await asyncio.sleep(0.05)     # simulates network time so concurrency is measurable
        if self.fail:
            raise self.fail
        return self.table.get(name)


def run(coro):
    return asyncio.run(coro)


def test_lookup_returns_normalised_names():
    service = NutritionService(CountingProvider())
    facts = run(service.lookup_many(["  EGG ", "Rice"]))
    assert facts == {"egg": (155, 12.6, 1.1, 10.6), "rice": (130, 2.7, 28.2, 0.3)}


def test_results_are_cached_until_ttl_expires():
    clock, provider = Clock(), CountingProvider()
    service = NutritionService(provider, ttl_seconds=100, clock=clock)
    run(service.lookup_many(["egg"]))
    run(service.lookup_many(["Egg", "egg"]))
    assert provider.calls == ["egg"] and service.cache_hits == 1     # FR-07: one provider call
    clock.now = 99
    run(service.lookup_many(["egg"]))
    assert provider.calls == ["egg"]
    clock.now = 101                                                    # expired
    run(service.lookup_many(["egg"]))
    assert provider.calls == ["egg", "egg"]


def test_ttl_zero_disables_the_cache():
    provider = CountingProvider()
    service = NutritionService(provider, ttl_seconds=0)
    run(service.lookup_many(["egg"]))
    run(service.lookup_many(["egg"]))
    assert len(provider.calls) == 2


def test_lookups_run_concurrently():
    names = [f"item{i}" for i in range(10)]
    provider = CountingProvider(table={n: (1, 1, 1, 1) for n in names})
    service = NutritionService(provider)
    loop = asyncio.new_event_loop()
    try:
        start = loop.time()
        loop.run_until_complete(service.lookup_many(names))
        elapsed = loop.time() - start
    finally:
        loop.close()
    assert len(provider.calls) == 10
    assert elapsed < 0.25      # 10 x 0.05 s would be 0.5 s if run one after another (FR-06)


def test_unknown_ingredient_raises_not_found_listing_every_name():
    service = NutritionService(CountingProvider())
    with pytest.raises(NutritionNotFound) as error:
        run(service.lookup_many(["egg", "dragon fruit", "Moon Cheese"]))
    assert error.value.names == ["dragon fruit", "moon cheese"]


def test_provider_failure_raises_unavailable_and_returns_no_partial_result():
    service = NutritionService(CountingProvider(fail=NutritionUnavailable("down", rate_limited=True)))
    with pytest.raises(NutritionUnavailable) as error:
        run(service.lookup_many(["egg", "rice"]))
    assert error.value.rate_limited is True


def test_unexpected_provider_error_becomes_unavailable():
    service = NutritionService(CountingProvider(fail=RuntimeError("boom")))
    with pytest.raises(NutritionUnavailable):
        run(service.lookup_many(["egg"]))


def test_mock_provider_uses_the_builtin_table():
    service = NutritionService(MockNutritionProvider())
    assert run(service.lookup_many(["chicken breast"]))["chicken breast"][0] == 165
    assert service.name_checker()("Chicken Breast") is True
    assert service.name_checker()("pizza") is False


USDA_SAMPLE = {
    "foods": [
        {"description": "Beer", "foodNutrients": [{"nutrientNumber": "203", "value": 0.5}]},   # no energy -> skipped
        {
            "description": "Chicken, breast, raw",
            "foodNutrients": [
                {"nutrientId": 1003, "nutrientNumber": "203", "nutrientName": "Protein", "unitName": "G", "value": 22.5},
                {"nutrientId": 1004, "nutrientNumber": "204", "nutrientName": "Total lipid (fat)", "unitName": "G", "value": 2.62},
                {"nutrientId": 1008, "nutrientNumber": "208", "nutrientName": "Energy", "unitName": "KCAL", "value": 120},
                {"nutrientId": 1062, "nutrientNumber": "268", "nutrientName": "Energy", "unitName": "kJ", "value": 502},
            ],
        },
    ]
}


def test_parse_usda_search_reads_energy_protein_fat_and_defaults_missing_carbs():
    assert parse_usda_search(USDA_SAMPLE) == (120.0, 22.5, 0.0, 2.62)


def test_parse_usda_search_ignores_kilojoule_only_energy_and_bad_payloads():
    kj_only = {"foods": [{"foodNutrients": [{"nutrientNumber": "208", "unitName": "kJ", "value": 500}]}]}
    assert parse_usda_search(kj_only) is None
    assert parse_usda_search({"foods": []}) is None
    assert parse_usda_search({}) is None
    assert parse_usda_search([]) is None


def test_prepared_food_matching():
    def food(description, kcal, protein, carbs, fat):
        return {"description": description, "foodNutrients": [
            {"nutrientId": i, "value": v, "unitName": u}
            for i, v, u in [(1008, kcal, "KCAL"), (1003, protein, "G"), (1005, carbs, "G"), (1004, fat, "G")]]}
    dry = food("Rice, white, raw", 359, 7, 80, 1)
    cooked = food("Rice, white, cooked", 130, 2.7, 28.2, .3)
    assert parse_usda_search({"foods": [dry, cooked]}, "white rice cooked") == (130, 2.7, 28.2, .3)
    assert parse_usda_search({"foods": [dry]}, "white rice cooked") is None
    powder = food("Broccoli powder", 386, 10, 75, 4)
    broccoli = food("Broccoli, cooked, boiled, drained, without salt", 35, 2.4, 7.2, .4)
    assert parse_usda_search({"foods": [powder, broccoli]}, "steamed broccoli") == (35, 2.4, 7.2, .4)
    from app.nutrition import ingredient_nutrition
    assert ingredient_nutrition("rice", 150, (130, 2.7, 28.2, .3))["calories"] == 195


def _food(description, kcal, protein, carbs, fat, fdc=1):
    return {"description": description, "fdcId": fdc, "foodNutrients": [
        {"nutrientId": 1008, "nutrientNumber": "208", "unitName": "KCAL", "value": kcal},
        {"nutrientId": 1003, "nutrientNumber": "203", "value": protein},
        {"nutrientId": 1005, "nutrientNumber": "205", "value": carbs},
        {"nutrientId": 1004, "nutrientNumber": "204", "value": fat},
    ]}


def test_clean_query_removes_punctuation_that_usda_rejects():
    from app.nutrition_service import clean_query

    assert clean_query("Pink sauce (mayonnaise-based) / spicy!") == "pink sauce mayonnaise based spicy"
    assert clean_query("  ") == ""


def test_look_alike_foods_are_not_matched():
    from app.nutrition_service import parse_usda_search

    rice = {"foods": [_food("Rice, white, cooked, glutinous", 97, 2, 21, 0.2, 1),
                      _food("Rice, white, long-grain, regular, cooked", 130, 2.7, 28.2, 0.3, 2)]}
    assert parse_usda_search(rice, "cooked white rice")[0] == 130
    broccoli = {"foods": [_food("Broccoli raab, cooked", 25, 3.8, 3.1, 0.5, 3),
                          _food("Broccoli, cooked, boiled, drained, without salt", 35, 2.4, 7.2, 0.4, 4)]}
    assert parse_usda_search(broccoli, "cooked broccoli")[0] == 35
    only_raab = {"foods": [_food("Broccoli raab, cooked", 25, 3.8, 3.1, 0.5, 3)]}
    assert parse_usda_search(only_raab, "cooked broccoli") is None


def test_query_variants_drop_descriptive_words():
    from app.nutrition_service import query_variants

    assert query_variants("mayonnaise based sauce")[0] == "mayonnaise based sauce"
    assert "mayonnaise" in query_variants("mayonnaise based sauce")
    variants = query_variants("canned red kidney beans")
    assert variants[0].startswith("canned red kidney beans")
    assert any(v.startswith("red kidney beans") for v in variants)
    assert query_variants("") == []


def test_simplified_names_match_usda_records():
    from app.nutrition_service import parse_usda_search

    beans = {"foods": [_food("Beans, kidney, red, mature seeds, canned, drained solids", 105, 7, 19, 0.5, 5)]}
    assert parse_usda_search(beans, "red kidney beans")[0] == 105
    mayo = {"foods": [_food("Salad dressing, mayonnaise, regular", 680, 1, 0.6, 75, 6)]}
    assert parse_usda_search(mayo, "mayonnaise")[0] == 680


def test_standard_broccoli_beats_chinese_broccoli_and_plain_dressing_beats_poppyseed():
    from app.nutrition_service import parse_usda_search

    broccoli = {"foods": [_food("Broccoli, Chinese, cooked", 50, 1.2, 4.7, 3.4, 1),
                          _food("Broccoli, cooked, boiled, drained, without salt", 35, 2.4, 7.2, 0.4, 2)]}
    assert parse_usda_search(broccoli, "cooked broccoli")[0] == 35
    dressing = {"foods": [_food("Salad dressing, poppyseed, creamy", 399, 0.9, 23.7, 33.3, 3),
                          _food("Salad dressing, ranch dressing, regular", 430, 1, 5.5, 45, 4)]}
    assert parse_usda_search(dressing, "creamy salad dressing") is None or parse_usda_search(dressing, "creamy salad dressing")[0] != 399


def test_singular_and_plural_names_match():
    from app.nutrition_service import parse_usda_search

    tomato = {"foods": [_food("Tomatoes, red, ripe, raw, year round average", 18, 0.9, 3.9, 0.2, 1)]}
    assert parse_usda_search(tomato, "raw tomato")[0] == 18
    beans = {"foods": [_food("Beans, kidney, red, mature seeds, cooked, boiled, with salt", 127, 8.7, 22.8, 0.5, 2)]}
    assert parse_usda_search(beans, "red kidney bean cooked")[0] == 127
    assert parse_usda_search({"foods": [_food("Hummus, commercial", 166, 8, 14, 10, 3)]}, "hummus")[0] == 166


def test_lookup_partial_reports_missing_names_without_failing():
    import asyncio

    from app.nutrition_service import NutritionService

    class Provider:
        name = "fake"

        async def fetch(self, name):
            return (18.0, 0.9, 3.9, 0.2) if name == "tomato" else None

    service = NutritionService(Provider(), ttl_seconds=60)
    found, missing = asyncio.run(service.lookup_partial(["Tomato", "halloumi"]))
    assert found == {"tomato": (18.0, 0.9, 3.9, 0.2)} and missing == ["halloumi"]


def test_ai_estimate_is_marked_in_the_result():
    from app.nutrition import AiEstimate, analyze_ingredients

    items = [{"name": "tomato", "grams": 100, "confidence": 0.9}, {"name": "halloumi", "grams": 50, "confidence": 0.8}]
    facts = {"tomato": (18.0, 0.9, 3.9, 0.2), "halloumi": AiEstimate((320.0, 22.0, 2.0, 25.0))}
    enriched, totals, status = analyze_ingredients(items, facts)
    assert status == "analyzed"
    assert "source" not in enriched[0]
    assert enriched[1]["source"] == "ai-estimate" and enriched[1]["calories"] == 160.0
    assert totals["calories"] == 178.0


def test_common_cooked_food_search_aliases_preserve_identity():
    from app.nutrition_service import query_variants, parse_usda_search
    assert query_variants('steamed broccoli')[0] == 'broccoli cooked'
    assert query_variants('cooked kidney beans')[0] == 'kidney beans cooked'
    beans = _food('Beans, kidney, red, mature seeds, cooked, boiled, with salt', 127, 8.7, 22.8, .5, 2)
    assert parse_usda_search({'foods':[beans]}, 'cooked kidney beans')[0] == 127
    raw = _food('Beans, kidney, red, raw', 330, 22, 60, 1, 3)
    assert parse_usda_search({'foods':[raw]}, 'cooked kidney beans') is None
