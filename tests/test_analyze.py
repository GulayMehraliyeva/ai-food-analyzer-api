import asyncio

from app.exceptions import AiProviderError, NutritionUnavailable
from app.monitoring import monitor
from app.nutrition_service import NutritionService
from app.services import services
from tests.conftest import A, ADMIN, B, CHICKEN_RICE, JPEG, PNG, FakeAi

URL = "/api/v1/analyze"


def upload(client, data=JPEG, name="meal.jpg", mime="image/jpeg", headers=A, **form):
    return client.post(URL, headers=headers, files={"image": (name, data, mime)}, data=form)


def test_analyze_returns_ingredients_nutrition_and_saves_to_history(make_client):
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    r = upload(client)
    assert r.status_code == 201
    assert r.headers["location"].startswith("/api/v1/meals/meal_")
    meal = r.json()["data"]
    assert meal["ownerId"] == "user-a" and meal["status"] == "analyzed"
    assert meal["title"] == "Chicken rice bowl" and meal["mealType"] == "lunch"
    assert [i["name"] for i in meal["ingredients"]] == ["chicken breast", "white rice"]
    assert meal["totals"] == {"calories": 507.5, "protein": 51.9, "carbs": 56.4, "fat": 6.0}   # FR-04
    assert meal["imagePath"].startswith("uploads/user-a/") and meal["imagePath"].endswith(".jpg")

    listed = client.get("/api/v1/meals", headers=A).json()
    assert listed["meta"]["total"] == 3 and meal["id"] in [m["id"] for m in listed["data"]]   # FR-08, FR-11


def test_uploaded_photo_can_be_downloaded_only_by_its_owner_or_admin(make_client):
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    meal = upload(client, data=PNG, name="x.png", mime="image/png").json()["data"]
    url = f"/api/v1/meals/{meal['id']}/image"
    r = client.get(url, headers=A)
    assert r.status_code == 200 and r.content == PNG
    assert client.get(url, headers=B).status_code == 404
    assert client.get(url, headers=ADMIN).status_code == 200
    assert client.get("/api/v1/meals/meal_101/image", headers=A).json()["error"]["code"] == "IMAGE_NOT_FOUND"


def test_form_fields_override_ai_suggestions(make_client):
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    r = upload(client, title="My dinner", mealType="dinner", notes="Restaurant")
    meal = r.json()["data"]
    assert (meal["title"], meal["mealType"], meal["notes"]) == ("My dinner", "dinner", "Restaurant")
    bad = upload(client, title="ab", mealType="brunch")
    assert bad.status_code == 400
    assert {d["field"] for d in bad.json()["error"]["details"]} == {"title", "mealType"}


def test_unknown_meal_returns_structured_result_without_crashing(make_client):      # FR-05
    client = make_client()
    services.ai = FakeAi('{"unknown": true, "ingredients": []}')
    r = upload(client)
    assert r.status_code == 201
    meal = r.json()["data"]
    assert meal["status"] == "unknown" and meal["ingredients"] == []
    assert meal["totals"] == {"calories": 0.0, "protein": 0.0, "carbs": 0.0, "fat": 0.0}
    assert "could not be identified" in r.json()["message"]


def test_invalid_ai_output_is_rejected_and_nothing_is_saved(make_client):          # FR-02
    client = make_client()
    services.ai = FakeAi("Sorry, I cannot help with that")
    r = upload(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "AI_INVALID_RESPONSE"
    assert client.get("/api/v1/meals", headers=A).json()["meta"]["total"] == 2


def test_ai_provider_failure_returns_502(make_client):
    client = make_client()
    services.ai = FakeAi(AiProviderError("gemini: HTTP 500"))
    r = upload(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "AI_UNAVAILABLE"
    assert "gemini" not in r.text      # internal details are not exposed


def test_only_jpeg_or_png_up_to_the_size_limit_are_accepted(make_client):          # FR-10
    client = make_client(max_upload_bytes=1000)
    services.ai = FakeAi(CHICKEN_RICE)
    gif = upload(client, data=b"GIF89a" + b"0" * 50, name="a.gif", mime="image/gif")
    assert gif.status_code == 415 and gif.json()["error"]["code"] == "UNSUPPORTED_MEDIA_TYPE"
    assert "JPEG and PNG" in gif.json()["error"]["message"]
    fake = upload(client, data=b"just text", name="photo.jpg", mime="image/jpeg")   # wrong content, right name
    assert fake.status_code == 415
    big = upload(client, data=JPEG + b"0" * 2000)
    assert big.status_code == 413 and big.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    empty = upload(client, data=b"")
    assert empty.status_code == 400
    assert services.ai.calls == 0      # the model is never called for rejected files


def test_missing_file_and_missing_token(make_client):
    client = make_client()
    r = client.post(URL, headers=A)
    assert r.status_code == 400 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    assert client.post(URL, files={"image": ("a.jpg", JPEG, "image/jpeg")}).status_code == 401


class FakeNutrition:
    name = "fake"

    def __init__(self, table=None, error=None, delay=0):
        self.table, self.error, self.delay, self.calls = table or {}, error, delay, 0

    async def fetch(self, name):
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.table.get(name)


def test_usda_outage_returns_502_and_no_partial_totals(make_client):                # FR-09
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    services.nutrition = NutritionService(FakeNutrition(error=NutritionUnavailable("The nutrition service could not be reached.")))
    r = upload(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "NUTRITION_UNAVAILABLE"
    assert "totals" not in r.json().get("data", {}) and r.json()["success"] is False
    assert client.get("/api/v1/meals", headers=A).json()["meta"]["total"] == 2     # nothing saved


def test_usda_rate_limit_returns_503(make_client):
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    services.nutrition = NutritionService(FakeNutrition(error=NutritionUnavailable("rate limit", rate_limited=True)))
    assert upload(client).status_code == 503


def test_ingredient_without_nutrition_data_returns_422_with_details(make_client):
    client = make_client()
    services.ai = FakeAi({"ingredients": [{"name": "dragon fruit", "grams": 100, "confidence": 0.6}]})
    r = upload(client)
    assert r.status_code == 422 and r.json()["error"]["code"] == "NUTRITION_NOT_FOUND"
    assert r.json()["error"]["details"][0]["field"] == "ingredients[0].name"


def test_unknown_to_usda_uses_marked_ai_estimate_and_edit_keeps_it(make_client):
    client = make_client()
    services.ai = FakeAi({"ingredients": [
        {"name": "chicken breast", "grams": 100, "confidence": 0.9},
        {"name": "dragon fruit", "grams": 100, "confidence": 0.6,
         "per100g": {"calories": 60, "protein": 1.2, "carbs": 13, "fat": 0.4}},
    ]})
    r = upload(client)
    assert r.status_code == 201, r.text
    meal = r.json()["data"]
    by_name = {i["name"]: i for i in meal["ingredients"]}
    assert by_name["dragon fruit"]["source"] == "ai-estimate" and by_name["dragon fruit"]["calories"] == 60.0
    assert "source" not in by_name["chicken breast"]
    # editing the grams recalculates with the stored estimate instead of failing with 400
    body = {"title": meal["title"], "mealType": meal["mealType"], "eatenAt": meal["eatenAt"],
            "imagePath": meal["imagePath"],
            "ingredients": [{"name": "chicken breast", "grams": 100, "confidence": 0.9},
                            {"name": "dragon fruit", "grams": 200, "confidence": 0.6}]}
    r = client.put(f"/api/v1/meals/{meal['id']}", headers=A, json=body)
    assert r.status_code == 200, r.text
    edited = {i["name"]: i for i in r.json()["data"]["ingredients"]}
    assert edited["dragon fruit"]["calories"] == 120.0 and edited["dragon fruit"]["source"] == "ai-estimate"


def test_slow_analysis_times_out_with_504(make_client):                              # FR-06
    client = make_client(analysis_timeout_seconds=0.05)
    services.ai = FakeAi(CHICKEN_RICE)
    services.nutrition = NutritionService(
        FakeNutrition({"chicken breast": (165, 31, 0, 3.6), "white rice": (130, 2.7, 28.2, 0.3)}, delay=0.5)
    )
    r = upload(client)
    assert r.status_code == 504 and r.json()["error"]["code"] == "ANALYSIS_TIMEOUT"


def test_nutrition_is_cached_between_analyses(make_client):                          # FR-07
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    provider = FakeNutrition({"chicken breast": (165, 31, 0, 3.6), "white rice": (130, 2.7, 28.2, 0.3)})
    services.nutrition = NutritionService(provider, ttl_seconds=3600)
    assert upload(client).status_code == 201
    assert upload(client, data=PNG, name="b.png", mime="image/png").status_code == 201
    assert provider.calls == 2      # two ingredients looked up once; the second photo hit the cache


def test_editing_ingredients_recalculates_totals_with_the_nutrition_source(make_client):   # FR-12
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    services.nutrition = NutritionService(
        FakeNutrition({"chicken breast": (165, 31, 0, 3.6), "white rice": (130, 2.7, 28.2, 0.3), "egg": (155, 12.6, 1.1, 10.6)})
    )
    meal = upload(client).json()["data"]
    body = {k: meal[k] for k in ("title", "mealType", "eatenAt", "imagePath")}
    body["ingredients"] = [{"name": "egg", "grams": 100, "confidence": 1}, {"name": "white rice", "grams": 100, "confidence": 0.9}]
    r = client.put(f"/api/v1/meals/{meal['id']}", headers=A, json=body)
    assert r.status_code == 200
    assert r.json()["data"]["totals"]["calories"] == 285.0
    body["ingredients"] = [{"name": "pizza", "grams": 100, "confidence": 1}]
    bad = client.put(f"/api/v1/meals/{meal['id']}", headers=A, json=body)
    assert bad.status_code == 400 and bad.json()["error"]["details"][0]["field"] == "ingredients[0].name"


def test_monitoring_endpoint_is_admin_only_and_reports_alerts(make_client):
    client = make_client()
    services.ai = FakeAi("garbage")
    for _ in range(5):
        upload(client)
    assert client.get("/api/v1/monitoring", headers=A).status_code == 403
    assert client.get("/api/v1/monitoring").status_code == 401
    data = client.get("/api/v1/monitoring", headers=ADMIN).json()["data"]
    assert [a["rule"] for a in data["alerts"]] == ["server_errors", "ai_failures"]
    assert [a["level"] for a in data["alerts"]] == ["ALERT", "WARNING"]
    assert data["counters"]["ai_failures"] == 5
    assert data["providers"]["storage"] == "in-memory"


def test_server_errors_are_counted_by_the_monitor(make_client):
    client = make_client()
    assert monitor.snapshot().get("http_5xx", 0) == 0
    services.ai = FakeAi(CHICKEN_RICE)
    client.get("/api/v1/meals", headers=A)
    assert monitor.snapshot()["requests"] >= 1


def test_health_reports_storage(client):
    data = client.get("/api/v1/health").json()["data"]
    assert data["status"] == "ok" and data["databaseStatus"] == "ok" and data["database"] == "in-memory"


def test_direct_analysis_with_estimates_never_substitutes_for_outage(make_client):
    client = make_client()
    services.ai = FakeAi({"ingredients": [{"name":"creamy sauce", "grams":40, "confidence":0.7,
        "per100g":{"calories":200,"protein":2,"carbs":5,"fat":19}}]})
    services.nutrition = NutritionService(FakeNutrition(error=NutritionUnavailable("USDA unavailable")))
    r = upload(client, review="false", allowAiEstimates="true")
    assert r.status_code == 502
    assert client.get("/api/v1/meals", headers=A).json()["meta"]["total"] == 2


def test_direct_analysis_automatically_saves_labelled_fallback(make_client):
    client = make_client()
    services.ai = FakeAi({"ingredients": [{"name":"creamy sauce", "grams":40, "confidence":0.7,
        "per100g":{"calories":200,"protein":2,"carbs":5,"fat":19}}]})
    services.nutrition = NutritionService(FakeNutrition())
    r = upload(client, review="false", allowAiEstimates="true")
    assert r.status_code == 201, r.text
    meal = r.json()["data"]
    assert meal["ingredients"][0]["source"] == "ai-estimate"
    assert meal["totals"]["calories"] == 80
    assert meal["id"] in [m["id"] for m in client.get("/api/v1/meals", headers=A).json()["data"]]



def test_direct_analysis_ignores_old_opt_out_and_prefers_usda(make_client):
    client = make_client()
    from app.nutrition import UsdaFacts
    class MixedNutrition:
        name = "test"
        async def fetch(self, name):
            if name == "white rice":
                return UsdaFacts((130, 2.7, 28.2, 0.3), 123, "Rice, white, cooked", "SR Legacy", 96)
            return None
    services.nutrition = NutritionService(MixedNutrition())
    services.ai = FakeAi({"ingredients": [
        {"name":"white rice", "grams":100, "confidence":0.9,
         "per100g":{"calories":300,"protein":5,"carbs":50,"fat":8}},
        {"name":"creamy sauce", "grams":40, "confidence":0.7,
         "per100g":{"calories":200,"protein":2,"carbs":5,"fat":19}},
    ]})
    r = upload(client, allowAiEstimates="false")
    assert r.status_code == 201, r.text
    meal = r.json()["data"]
    rows = {i["name"]: i for i in meal["ingredients"]}
    assert rows["white rice"]["source"] == "usda"
    assert rows["white rice"]["calories"] == 130
    assert rows["creamy sauce"]["source"] == "ai-estimate"
    assert rows["creamy sauce"]["calories"] == 80
    assert meal["totals"]["calories"] == 210
    saved = client.get(f"/api/v1/meals/{meal['id']}", headers=A).json()["data"]
    assert saved["ingredients"] == meal["ingredients"]


def test_automatic_fallback_rejects_invalid_estimate_without_saving(make_client):
    client = make_client()
    services.nutrition = NutritionService(FakeNutrition())
    services.ai = FakeAi({"ingredients": [{"name":"creamy sauce", "grams":40, "confidence":0.7,
        "per100g":{"calories":2000,"protein":2,"carbs":5,"fat":19}}]})
    r = upload(client)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "NUTRITION_NOT_FOUND"
    assert client.get("/api/v1/meals", headers=A).json()["meta"]["total"] == 2
