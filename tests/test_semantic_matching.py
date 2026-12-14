import asyncio
import json
import httpx
import pytest
from app.ai.food_matching import GeminiFoodMatcher
from app.ai.providers import GeminiProvider
from app.exceptions import NutritionUnavailable
from app.nutrition_service import UsdaNutritionProvider, semantic_compatible, semantic_choice, rank_usda_search
from tests.test_final_regressions import food, upload
from tests.conftest import FakeAi, A
from app.services import services
from app.nutrition_service import NutritionService


def test_semantic_expansion_and_one_click_usda_only(make_client):
    client = make_client()
    calls = []
    def usda(request):
        q = json.loads(request.content)['query']; calls.append(q)
        records = {
            'mixed vegetable salad with mayonnaise': [food('Vegetable salad, mixed, with mayonnaise dressing', 155, 2, 12, 11, 741)],
            'chicken thigh cooked': [food('Chicken thigh cooked roasted', 179, 25, 0, 8, 742)],
            'raw cucumber': [food('Cucumber raw', 16, .7, 3, .1, 743)],
        }
        return httpx.Response(200, json={'foods': records.get(q, [])})
    async def match(name, candidates, *, allow_queries=True):
        if allow_queries:
            return {'fdcId': None, 'queries': ['mixed vegetable salad with mayonnaise']}
        assert [c.fdc_id for c in candidates] == [741]
        return {'fdcId': 741, 'calories': 9999}
    services.nutrition = NutritionService(UsdaNutritionProvider('test', client=httpx.AsyncClient(transport=httpx.MockTransport(usda)), semantic_matcher=match))
    services.ai = FakeAi({'ingredients': [{'name': n, 'grams': 100, 'confidence': .9} for n in ('grilled chicken thighs', 'raw creamy vegetable salad', 'raw cucumber')]})
    result = upload(client, allowAiEstimates='false')
    assert result.status_code == 201, result.text
    meal = result.json()['data']
    assert meal['totals']['calories'] == 350
    assert all(i['source'] == 'usda' for i in meal['ingredients'])
    assert {i['fdcId'] for i in meal['ingredients']} == {741,742,743}
    assert client.get('/api/v1/meals/'+meal['id'],headers=A).status_code == 200
    assert 'mixed vegetable salad with mayonnaise' in calls


def test_semantic_id_and_nutrients_cannot_be_invented():
    records = rank_usda_search({'foods':[food('Mixed vegetable salad with mayonnaise dressing', 155,2,12,11,741)]}, require_macros=True)
    assert semantic_choice({'fdcId':999},records) is None
    assert semantic_choice({'fdcId':True},records) is None
    result = semantic_choice({'fdcId':741,'calories':9999},records)
    assert result[0]==155 and result.score<95
    incomplete = food('Vegetable salad with mayonnaise',fdc=742); incomplete['foodNutrients'].pop()
    assert rank_usda_search({'foods':[incomplete]},require_macros=True)==[]


@pytest.mark.parametrize('name,description',[
 ('cooked brown rice','Rice, brown, dry'),('cooked brown rice','Rice, white, cooked'),
 ('grilled chicken thigh','Chicken breast, cooked'),('grilled chicken thigh','Chicken thigh, raw'),
 ('grilled chicken thigh','Chicken thigh, cooked, breaded'),('raw creamy vegetable salad','Cabbage raw'),
 ('raw creamy vegetable salad','Coleslaw with vinegar dressing'),('raw creamy vegetable salad','Potato salad with mayonnaise')])
def test_semantic_hard_veto(name,description):
    assert not semantic_compatible(name,description)


def test_usda_outage_cannot_trigger_semantic_fallback():
    async def matcher(*args,**kwargs): pytest.fail('Must not call semantic matcher during USDA outage')
    p=UsdaNutritionProvider('test',client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(503))),semantic_matcher=matcher)
    with pytest.raises(NutritionUnavailable): asyncio.run(p.fetch('salad'))


def test_real_matcher_request_returns_json_only_and_hides_credentials():
    def handler(r):
        body=json.loads(r.content)
        assert 'secret' not in json.dumps(body)
        assert r.headers['x-goog-api-key']=='secret'
        return httpx.Response(200,json={'candidates':[{'content':{'parts':[{'text':'{"fdcId": 741, "queries": []}'}]}}]})
    p=GeminiProvider('secret','gemini-3.1-flash-lite',client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    matcher=GeminiFoodMatcher(p)
    assert asyncio.run(matcher('salad',[]))['fdcId']==741
