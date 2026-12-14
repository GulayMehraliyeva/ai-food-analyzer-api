"""Regression coverage for the final review, accuracy and resilience changes."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from io import BytesIO

import httpx
import pytest
from PIL import Image

from app.ai.schema import parse_ai_response
from app.exceptions import NutritionUnavailable, UploadError
from app.nutrition import UsdaFacts, analyze_ingredients
from app.nutrition_service import NutritionService, UsdaNutritionProvider, parse_usda_search
from app.services import services
from app.uploads import optimize_image
from tests.conftest import A, B, ADMIN, FakeAi, CHICKEN_RICE, JPEG


def food(description, kcal=130, protein=2.7, carbs=28.2, fat=.3, fdc=1, kind="SR Legacy"):
    return {"description": description, "fdcId": fdc, "dataType":kind, "foodNutrients":[
        {"nutrientId":k,"value":v,"unitName":u} for k,v,u in
        [(1008,kcal,"KCAL"),(1003,protein,"G"),(1005,carbs,"G"),(1004,fat,"G")]]}


def test_live_matching_rejects_dry_and_processed_and_preserves_source():
    records = {"foods":[food("Chicken breast, roll, oven roasted",134,14.6,1.79,7.65),food("Chicken breast, meat only, cooked",165,31,0,3.6,2)]}
    facts = parse_usda_search(records,"cooked chicken breast")
    assert facts.fdc_id == 2
    result,totals,_ = analyze_ingredients([{"name":"cooked chicken breast","grams":150,"confidence":.9}],{"cooked chicken breast":facts})
    assert result[0]["source"]=="usda" and result[0]["fdcId"]==2
    assert result[0]["per100g"]["protein"]==31 and totals["calories"]==247.5
    assert parse_usda_search({"foods":[food("Rice, brown, dry",360)]},"cooked brown rice") is None
    assert parse_usda_search({"foods":[food("Rice, white, cooked")]},"cooked brown rice") is None
    assert parse_usda_search({"foods":[food("Cream")]},"cream sauce") is None


def test_match_with_close_energy_disagreement_is_labelled_approximate():
    records={"foods":[food("Chicken breast cooked",130,25,0,3,1),food("Chicken breast cooked",240,26,0,14,2)]}
    result = parse_usda_search(records,"cooked chicken breast")
    assert result.fdc_id in (1,2) and result.score <= 90
    assert tuple(result) in ((130,25,0,3),(240,26,0,14))
    assert parse_usda_search({"foods":list(reversed(records["foods"]))},"cooked chicken breast").fdc_id == result.fdc_id


def test_usda_retry_and_search_variants_do_not_relax_identity():
    calls=[]
    def handler(request):
        calls.append(json.loads(request.content))
        if len(calls)==1: return httpx.Response(503)
        return httpx.Response(200,json={"foods":[food("Rice brown dry",360)]})
    provider=UsdaNutritionProvider("secret",client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert asyncio.run(provider.fetch("cooked brown rice")) is None
    assert calls[0]==calls[1] and len(calls)>=2


def test_usda_http_400_is_not_missing_food():
    def handler(request): return httpx.Response(400,json={"message":"secret"})
    provider=UsdaNutritionProvider("secret",client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(NutritionUnavailable): asyncio.run(provider.fetch("tomato"))


def test_real_image_decode_and_resize():
    buf=BytesIO();Image.new("RGBA",(1500,600),(0,100,0,120)).save(buf,format="PNG")
    data,mime=optimize_image(buf.getvalue()); assert mime=="image/jpeg"
    with Image.open(BytesIO(data)) as im: assert im.mode=="RGB" and im.width==1024
    with pytest.raises(UploadError): optimize_image(JPEG)


def test_structured_preparation_applied_to_identity():
    result=parse_ai_response({"ingredients":[{"name":"brown rice","grams":100,"confidence":.9,"preparation":"cooked","portionUncertainty":"high"}]})
    assert result.ingredients[0]["name"]=="cooked brown rice" and result.ingredients[0]["portionUncertainty"]=="high"


class Provider:
    name="fake"
    def __init__(self):
        self.calls=[]
        self.review_candidates={"dragon fruit":[UsdaFacts((60,1,13,.5),88,"Dragon fruit, raw","SR Legacy",75)]}
    async def fetch(self,name):
        self.calls.append(name)
        if name=="white rice": return UsdaFacts((130,2.7,28.2,.3),123,"Rice, white, cooked","SR Legacy",96)
        return None


def upload(client,**form):
    return client.post("/api/v1/analyze",headers=A,files={"image":("meal.jpg",JPEG,"image/jpeg")},data=form)


def draft_setup(make_client):
    client=make_client(); provider=Provider(); services.nutrition=NutritionService(provider)
    services.ai=FakeAi({"ingredients":[{"name":"white rice","grams":100,"confidence":.95},{"name":"dragon fruit","grams":100,"confidence":.7,"per100g":{"calories":60,"protein":1,"carbs":13,"fat":.5}}]})
    return client,provider


def test_review_is_private_not_saved_and_candidate_confirmation(make_client):
    client,provider=draft_setup(make_client)
    before=client.get("/api/v1/meals",headers=A).json()["meta"]["total"]
    response=upload(client,review="true",totalWeight="400")
    assert response.status_code==200,response.text
    draft=response.json()["data"]
    assert [r["grams"] for r in draft["ingredients"]]==[200,200]
    assert draft["ingredients"][1]["aiEstimate"] is None
    assert client.get("/api/v1/meals",headers=A).json()["meta"]["total"]==before
    path=f"/api/v1/analysis-drafts/{draft['draftId']}/save"
    rows=[{"name":"white rice","grams":150,"confidence":.95},{"name":"dragon fruit","grams":50,"confidence":.7,"selectedFdcId":88}]
    assert client.post(path,headers=B,json={"ingredients":rows}).status_code==404
    assert client.post(path,headers=A,json={"ingredients":[rows[0],dict(rows[1],selectedFdcId=999)]}).status_code==400
    r=client.post(path,headers=A,json={"ingredients":rows});assert r.status_code==201,r.text
    meal=r.json()["data"]; assert meal["totals"]["calories"]==225
    assert meal["ingredients"][1]["fdcId"]==88
    assert client.post(path,headers=A,json={"ingredients":rows}).status_code==404
    assert client.get("/api/v1/meals",headers=A).json()["meta"]["total"]==before+1
    # No new nutrition request needed for a weight-only edit.
    body={k:meal[k] for k in ("title","mealType","eatenAt","imagePath")}
    body["ingredients"]=[dict(name=i["name"],grams=100,confidence=i["confidence"]) for i in meal["ingredients"]]
    calls=len(provider.calls);updated=client.put(f"/api/v1/meals/{meal['id']}",headers=A,json=body)
    assert updated.status_code==200,updated.text
    assert len(provider.calls)==calls and updated.json()["data"]["totals"]["calories"]==190


def test_ai_estimate_is_automatic_for_direct_analysis_and_outage_is_not_estimate(make_client):
    client,provider=draft_setup(make_client)
    r=upload(client); assert r.status_code==201, r.text
    meal=r.json()["data"]
    assert {i["name"]:i["source"] for i in meal["ingredients"]}=={"white rice":"usda","dragon fruit":"ai-estimate"}
    assert meal["totals"]["calories"]==190
    assert client.get(f"/api/v1/meals/{meal['id']}",headers=A).status_code==200
    draft=upload(client,review="true",allowAiEstimates="true").json()["data"]
    row=draft["ingredients"][1]; assert row["aiEstimate"]["source"]=="ai-estimate"
    path=f"/api/v1/analysis-drafts/{draft['draftId']}/save"
    rows=[{"name":"white rice","grams":100,"confidence":.95},{"name":"dragon fruit","grams":100,"confidence":.7}]
    assert client.post(path,headers=A,json={"ingredients":rows}).status_code==400
    rows[1]["useAiEstimate"]=True
    r=client.post(path,headers=A,json={"ingredients":rows});assert r.status_code==201,r.text
    assert r.json()["data"]["ingredients"][1]["source"]=="ai-estimate"
    class Down:
        name="fake"
        async def fetch(self,name): raise NutritionUnavailable("Unavailable")
    services.nutrition=NutritionService(Down())
    assert upload(client,review="true",allowAiEstimates="true").status_code==502


def test_draft_discard_and_summary_owner_isolation(make_client):
    client,_=draft_setup(make_client)
    draft=upload(client,review="true").json()["data"]
    path=f"/api/v1/analysis-drafts/{draft['draftId']}"
    assert client.delete(path,headers=B).status_code==404
    assert client.delete(path,headers=A).status_code==200
    assert client.post(path+"/save",headers=A,json={"ingredients":[]}).status_code==404
    listing=client.get("/api/v1/meals",headers=A).json()["data"]
    summary=client.get("/api/v1/meals/summary",headers=A).json()["data"]
    assert summary["mealCount"]==len(listing)
    assert all(m["ownerId"]=="user-a" for m in summary["recentMeals"])
    assert client.get("/api/v1/meals?search=no-such-ingredient",headers=A).json()["meta"]["total"]==0
    assert client.get("/api/v1/meals/summary?start=wrong",headers=A).status_code==400


def test_persistent_cache_reuses_verified_snapshot():
    class Pool:
        def __init__(self): self.row=None
        async def fetchrow(self,sql,key): return self.row
        async def execute(self,sql,key,value,ttl): self.row={"facts":value,"expires_at":datetime.now(timezone.utc)+timedelta(seconds=ttl)}
    async def run():
        provider=Provider(); pool=Pool(); first=NutritionService(provider);first.pool=pool
        facts=await first.lookup_many(["white rice"])
        second=NutritionService(provider);second.pool=pool
        cached=await second.lookup_many(["white rice"])
        assert cached==facts and cached["white rice"].fdc_id==123 and len(provider.calls)==1
    asyncio.run(run())


def test_concurrent_identical_food_queries_are_deduplicated():
    class Slow(Provider):
        async def fetch(self,name): await asyncio.sleep(.01); return await super().fetch(name)
    async def run():
        provider=Slow();service=NutritionService(provider)
        a,b=await asyncio.gather(service.lookup_many(["white rice"]),service.lookup_many(["white rice"]))
        assert a==b and provider.calls==["white rice"]
    asyncio.run(run())


def test_rate_limit_authentication(make_client):
    from app.main import app
    from tests.test_live_auth import Pool
    client=make_client();app.state.account_pool=Pool()
    try:
        for _ in range(10):
            assert client.post("/api/v1/auth/login",json={"email":"test@example.com","password":"wrong"}).status_code==401
        assert client.post("/api/v1/auth/login",json={"email":"test@example.com","password":"wrong"}).status_code==429
    finally: app.state.account_pool=None


def test_grilled_thigh_matches_roasted_cut_not_raw_or_processed():
    records = {"foods": [food("Chicken thigh raw", 120, 20, 0, 4, 1),
                         food("Chicken thigh cooked breaded", 270, 20, 15, 18, 2),
                         food("Chicken breast cooked", 165, 31, 0, 3.6, 3),
                         food("Chicken, broilers or fryers, thigh, meat only, cooked, roasted", 179, 25, 0, 8, 4)]}
    result = parse_usda_search(records, "grilled chicken thighs")
    assert result.fdc_id == 4 and result.score < 95
    assert parse_usda_search({"foods": records["foods"][:3]}, "grilled chicken thighs") is None


def test_creamy_coleslaw_alias_rejects_raw_cabbage_and_vinegar():
    records = {"foods": [food("Cabbage, raw", 25, 1, 6, 0, 1),
                         food("Coleslaw, vinegar dressing", 60, 1, 12, 2, 2),
                         food("Coleslaw", 150, 1, 14, 10, 3)]}
    result = parse_usda_search(records, "raw creamy vegetable coleslaw salad")
    assert result.fdc_id == 3 and result.score < 95
    assert parse_usda_search({"foods":records["foods"][:2]}, "raw creamy vegetable coleslaw salad") is None


def test_usda_only_automatic_meal_with_common_food_aliases(make_client):
    client = make_client()
    calls = []
    def handler(request):
        query = json.loads(request.content)["query"]
        calls.append(query)
        records = {
            "chicken thigh cooked": [food("Chicken, thigh, meat only, cooked, roasted", 179, 25, 0, 8, 101)],
            "coleslaw": [food("Coleslaw", 150, 1, 14, 10, 102)],
            "raw cucumber": [food("Cucumber, raw", 16, .7, 3, .1, 103)],
        }
        return httpx.Response(200, json={"foods":records.get(query,[])})
    services.nutrition = NutritionService(UsdaNutritionProvider("test", client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    services.ai = FakeAi({"ingredients":[{"name":name,"grams":100,"confidence":.9} for name in ("grilled chicken thighs","raw creamy vegetable coleslaw salad","raw cucumber")]})
    r = upload(client, allowAiEstimates="false")
    assert r.status_code == 201, r.text
    meal = r.json()["data"]
    assert meal["totals"]["calories"] == 345
    assert {i["fdcId"] for i in meal["ingredients"]} == {101,102,103}
    assert all(i["source"] == "usda" for i in meal["ingredients"])
    assert client.get(f"/api/v1/meals/{meal['id']}", headers=A).status_code == 200
    assert len(calls) == 3


def test_canned_kidney_beans_are_possible_cooked_equivalent():
    records = {"foods":[food("Beans, kidney, red, mature seeds, canned, drained solids", 105, 7, 19, .5, 9)]}
    result = parse_usda_search(records,"cooked kidney beans")
    assert result.fdc_id == 9 and result.score < 95
