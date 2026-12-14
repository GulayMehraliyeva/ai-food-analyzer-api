import asyncio
import json
import httpx
import pytest
from app.settings import Settings
from app.ai.providers import build_ai_provider, GeminiProvider
from app.nutrition_service import _match_score, semantic_compatible


def test_hosted_defaults_and_explicit_empty_fallback():
    s = Settings.from_env({'AI_PROVIDER':'gemini', 'GEMINI_API_KEY':'test', 'GEMINI_FALLBACK_MODELS':''})
    assert s.gemini_model == 'gemma-4-26b-a4b-it'
    assert s.gemini_fallback_models == ()
    assert s.ai_timeout_seconds == 60 and s.analysis_timeout_seconds == 120
    p = build_ai_provider(s)
    assert isinstance(p, GeminiProvider) and p.budget == 60 and p.fallback_models == ()


@pytest.mark.parametrize('name,record', [('Fresh tomato','Tomatoes, fresh, cooked'), ('Grilled chicken thigh','Chicken thigh, meat only, cooked, stewed'), ('Roasted squash','Spaghetti squash, cooked')])
def test_reject_incompatible_records(name, record):
    assert _match_score(name, record) is None
    assert not semantic_compatible(name, record)


def test_compatible_records_still_match():
    assert _match_score('Fresh tomato', 'Tomatoes, raw') is not None
    assert _match_score('Grilled chicken thigh', 'Chicken thigh, meat only, cooked, roasted') is not None


def test_hosted_gemma_image_transport():
    def handler(req):
        assert req.url.path.endswith('/gemma-4-26b-a4b-it:generateContent')
        assert req.headers['x-goog-api-key'] == 'test'
        assert json.loads(req.content)['contents'][0]['parts'][1]['inlineData']['mimeType'] == 'image/jpeg'
        return httpx.Response(200, json={'candidates':[{'content':{'parts':[{'text':'{"ingredients":[{"name":"farro","grams":100,"confidence":0.9,"per100g":{"calories":150,"protein":5,"carbs":30,"fat":1}}]}'}]}}]})
    p = build_ai_provider(Settings.from_env({'AI_PROVIDER':'gemini','GEMINI_API_KEY':'test'}), client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    async def run():
        try: return await p.analyze_image(b'photo','image/jpeg')
        finally: await p.aclose()
    assert json.loads(asyncio.run(run()))['ingredients'][0]['name'] == 'farro'


def test_hosted_gemma_automatic_mixed_sources_end_to_end(make_client):
    """Mock only external Google/USDA HTTP; exercise the real upload, save and read API."""
    import io
    from PIL import Image
    from tests.conftest import A
    from app.services import services
    from app.nutrition_service import NutritionService, UsdaNutritionProvider
    client = make_client()
    answer = {'title':'Chicken and farro', 'ingredients':[
        {'name':'grilled chicken thigh','grams':100,'confidence':0.9,'per100g':{'calories':230,'protein':24,'carbs':0,'fat':16}},
        {'name':'cooked farro','grams':100,'confidence':0.8,'per100g':{'calories':150,'protein':5,'carbs':30,'fat':1}}
    ]}
    def google(req):
        assert req.url.path.endswith('/gemma-4-26b-a4b-it:generateContent')
        return httpx.Response(200,json={'candidates':[{'content':{'parts':[{'text':json.dumps(answer)}]}}]})
    def usda(req):
        query = json.loads(req.content)['query']
        foods = []
        if 'chicken' in query:
            foods = [{'fdcId':123,'description':'Chicken thigh, meat only, cooked, roasted','dataType':'SR Legacy','foodNutrients':[
                {'nutrientId':1008,'unitName':'KCAL','value':180}, {'nutrientId':1003,'value':25}, {'nutrientId':1005,'value':0}, {'nutrientId':1004,'value':8}
            ]}]
        return httpx.Response(200,json={'foods':foods})
    services.ai = build_ai_provider(Settings.from_env({'AI_PROVIDER':'gemini','GEMINI_API_KEY':'test'}),client=httpx.AsyncClient(transport=httpx.MockTransport(google)))
    services.nutrition = NutritionService(UsdaNutritionProvider('test',client=httpx.AsyncClient(transport=httpx.MockTransport(usda))))
    photo = io.BytesIO(); Image.new('RGB',(32,32),'green').save(photo,format='JPEG')
    r = client.post('/api/v1/analyze',headers=A,files={'image':('meal.jpg',photo.getvalue(),'image/jpeg')})
    assert r.status_code == 201, r.text
    meal = r.json()['data']
    assert {i['name']:i['source'] for i in meal['ingredients']} == {'grilled chicken thigh':'usda','cooked farro':'ai-estimate'}
    assert meal['totals']['calories'] == 330
    assert client.get('/api/v1/meals/'+meal['id'],headers=A).json()['data']['ingredients'] == meal['ingredients']
