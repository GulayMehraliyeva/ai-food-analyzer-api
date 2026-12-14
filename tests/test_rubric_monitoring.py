from fastapi.testclient import TestClient
from app.monitoring import Monitor, monitor
from scripts.notification_inbox import app as inbox_app
from scripts.watchdog import Watchdog, make_notifier
from tests.conftest import A, ADMIN, FakeAi, CHICKEN_RICE
from tests.test_final_regressions import upload

TOKEN = 'a' * 40


def test_metric_categories_and_business_window():
    now = [1000.0]
    m = Monitor(clock=lambda: now[0], saved_meal_threshold=1)
    assert {r['category'] for r in m.rubric_metrics()} == {'System', 'Business', 'AI'}
    m.record_upload_result(True)
    assert not any(a.rule == 'saved_meal_volume' for a in m.evaluate())
    m.record_upload_result(False)
    a = next(a for a in m.evaluate() if a.rule == 'saved_meal_volume')
    assert a.metric and a.value == '1' and a.threshold == '>= 1'
    now[0] += 301
    assert not any(a.rule == 'saved_meal_volume' for a in m.evaluate())
    assert m.totals['successful_meal_analyses'] == 1


def test_all_alerts_have_metric_value_threshold():
    m = Monitor(saved_meal_threshold=1)
    for _ in range(10):
        m.record_request(503); m.record_ai_call(False); m.record_usda_call(False); m.record_upload_result(True)
    m.record_db_error(); m.record_analysis_time(30); m.record_usda_rate_limit(1); m.record_upload_result(False)
    assert len(m.evaluate()) == 8
    assert all(a.metric and a.value and a.threshold for a in m.evaluate())


def test_notification_receiver_auth_and_escaping(tmp_path, monkeypatch):
    monkeypatch.setenv('ALERT_INBOX_FILE', str(tmp_path/'inbox.db'))
    monkeypatch.setenv('WATCHDOG_TOKEN', TOKEN)
    client = TestClient(inbox_app)
    assert client.post('/notify',json={'message':'no'}).status_code == 401
    assert client.post('/notify',headers={'Authorization':'Bearer wrong'},json={'message':'no'}).status_code == 401
    assert client.post('/notify',headers={'Authorization':'Bearer '+TOKEN},json={'message':'<script>hello</script>'}).status_code == 201
    page = client.get('/').text
    assert '&lt;script&gt;hello&lt;/script&gt;' in page and '<script>' not in page
    assert TOKEN not in page


def test_real_save_to_monitor_watchdog_to_receiver(make_client, monkeypatch, tmp_path):
    # Actual analysis route and notification persistence, with controlled recognition/nutrition and in-process HTTP adapter.
    from app.services import services
    client = make_client()
    services.ai = FakeAi(CHICKEN_RICE)
    monkeypatch.setattr(monitor, 'saved_meal_threshold', 1)
    monkeypatch.setenv('ALERT_INBOX_FILE', str(tmp_path/'inbox.db'))
    monkeypatch.setenv('WATCHDOG_TOKEN', TOKEN)
    inbox = TestClient(inbox_app)
    response = upload(client)
    assert response.status_code == 201, response.text
    assert client.get('/api/v1/monitoring',headers=A).status_code == 403
    data = client.get('/api/v1/monitoring',headers=ADMIN).json()['data']
    assert len(data['metrics']) == 3
    def fetch(url, headers=None):
        r = client.get('/api/v1/health' if url.endswith('/health') else '/api/v1/monitoring', headers=headers or {})
        return r.status_code, r.json()
    def notify(message):
        return inbox.post('/notify',headers={'Authorization':'Bearer '+TOKEN},json={'message':message}).status_code == 201
    dog = Watchdog('http://backend/api/v1','admin-token',notify,fetch=fetch)
    dog.check_once(); dog.check_once()
    page = inbox.get('/').text
    assert 'Successful meal analyses saved in 5m' in page and 'Value: 1' in page and 'Threshold: &gt;= 1' in page
    assert page.count('Saved meal activity reached') == 1


def test_failed_notification_delivery_retried():
    attempts=[]
    def notify(message):
        attempts.append(message)
        return len(attempts)>1
    dog = Watchdog('http://backend/api/v1','token',notify)
    for _ in range(3):
        dog._send_once('business','test message')
    assert attempts == ['test message','test message']
