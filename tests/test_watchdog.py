import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("watchdog_script", Path(__file__).resolve().parent.parent / "scripts" / "watchdog.py")
watchdog_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog_script)
Watchdog = watchdog_script.Watchdog

HEALTH_OK = (200, {"success": True, "data": {"status": "ok"}})


class Clock:
    def __init__(self):
        self.now = 1_700_000_000.0

    def __call__(self):
        return self.now


class Backend:
    """A scripted backend: `up` toggles health, `alerts` is what /monitoring returns."""

    def __init__(self):
        self.up, self.alerts, self.monitoring_status = True, [], 200

    def __call__(self, url, headers=None):
        if url.endswith("/health"):
            if not self.up:
                raise OSError("connection refused")
            return HEALTH_OK
        assert headers == {"Authorization": "Bearer admin-token"}
        return self.monitoring_status, {"success": True, "data": {"alerts": self.alerts}}


def make(backend=None):
    sent, clock = [], Clock()
    backend = backend or Backend()
    dog = Watchdog("http://x/api/v1", "admin-token", sent.append, fetch=backend, clock=clock, failures_to_alert=3, cooldown=600)
    return dog, backend, sent, clock


def test_alert_only_after_three_failures_in_a_row():
    dog, backend, sent, _ = make()
    backend.up = False
    dog.check_once()
    dog.check_once()
    assert sent == []
    dog.check_once()
    assert len(sent) == 1 and sent[0].startswith("[ALERT] Food Analyzer backend is down since ")
    dog.check_once()
    assert len(sent) == 1       # no repeat while it stays down


def test_one_failure_between_successes_does_not_alert_and_recovery_is_reported():
    dog, backend, sent, _ = make()
    backend.up = False
    dog.check_once()
    backend.up = True
    dog.check_once()
    backend.up = False
    dog.check_once()
    dog.check_once()
    assert sent == []           # the streak was reset by the success
    dog.check_once()
    assert len(sent) == 1
    backend.up = True
    dog.check_once()
    assert sent[-1] == "[INFO] Food Analyzer backend is back up"


def test_backend_rules_are_forwarded_with_cooldown():
    dog, backend, sent, clock = make()
    backend.alerts = [{"rule": "ai_failures", "level": "WARNING", "message": "Ingredient recognition AI is failing (14% errors in the last 10 min)"}]
    dog.check_once()
    dog.check_once()
    assert sent == ["[WARNING] Ingredient recognition AI is failing (14% errors in the last 10 min)"]
    clock.now += 601
    dog.check_once()
    assert len(sent) == 2       # repeated after the cooldown


def test_bad_token_is_reported_once():
    dog, backend, sent, _ = make()
    backend.monitoring_status = 403
    dog.check_once()
    dog.check_once()
    assert len(sent) == 1 and "WATCHDOG_TOKEN" in sent[0]
