from app.monitoring import Monitor


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def make():
    clock = Clock()
    return Monitor(clock=clock), clock


def rules(monitor):
    return {a.rule: a for a in monitor.evaluate()}


def test_no_alerts_when_quiet():
    monitor, _ = make()
    assert monitor.evaluate() == []


def test_server_errors_three_in_a_minute():
    monitor, clock = make()
    monitor.record_request(500)
    monitor.record_request(500)
    assert "server_errors" not in rules(monitor)
    monitor.record_request(503)
    alert = rules(monitor)["server_errors"]
    assert alert.level == "ALERT" and "3 HTTP 5xx in the last minute" in alert.message
    clock.advance(61)
    assert "server_errors" not in rules(monitor)   # the window moved on


def test_client_errors_do_not_count_as_server_errors():
    monitor, _ = make()
    for _ in range(10):
        monitor.record_request(404)
    assert monitor.evaluate() == []


def test_database_error_alert_expires_after_five_minutes():
    monitor, clock = make()
    monitor.record_db_error()
    assert rules(monitor)["database"].message == "Cannot save analysis history to PostgreSQL"
    clock.advance(301)
    assert "database" not in rules(monitor)


def test_slow_analysis_warning_uses_the_average():
    monitor, _ = make()
    monitor.record_analysis_time(10)
    monitor.record_analysis_time(14)
    assert "slow_analysis" not in rules(monitor)
    monitor.record_analysis_time(30)
    assert rules(monitor)["slow_analysis"].message == "Meal analysis is slow (avg 18.0 s)"


def test_ai_failure_rule_needs_five_calls_and_more_than_ten_percent():
    monitor, _ = make()
    for _ in range(4):
        monitor.record_ai_call(False)
    assert "ai_failures" not in rules(monitor)          # fewer than 5 calls
    monitor.record_ai_call(False)
    assert rules(monitor)["ai_failures"].level == "WARNING"
    monitor.reset()
    for _ in range(19):
        monitor.record_ai_call(True)
    monitor.record_ai_call(False)
    assert "ai_failures" not in rules(monitor)          # 5% failures is fine
    monitor.record_ai_call(False)
    monitor.record_ai_call(False)
    assert "ai_failures" in rules(monitor)              # 3 of 22 = 13.6%


def test_usda_failures_and_rate_limit():
    monitor, clock = make()
    for _ in range(4):
        monitor.record_usda_call(False)
    assert "usda_failures" not in rules(monitor)
    monitor.record_usda_call(False)
    assert rules(monitor)["usda_failures"].level == "ALERT"
    clock.advance(301)
    assert "usda_failures" not in rules(monitor)

    monitor.record_usda_rate_limit(500)
    assert "usda_rate_limit" not in rules(monitor)
    monitor.record_usda_rate_limit(40)
    assert "40 requests left" in rules(monitor)["usda_rate_limit"].message


def test_unknown_meal_share_over_last_twenty_uploads():
    monitor, _ = make()
    for _ in range(12):
        monitor.record_upload_result(True)
    for _ in range(8):
        monitor.record_upload_result(False)
    alert = rules(monitor)["unknown_meals"]
    assert alert.level == "INFO" and alert.message == "12 of the last 20 uploads were not recognized as meals"
    for _ in range(10):                                  # older uploads fall out of the window
        monitor.record_upload_result(False)
    assert "unknown_meals" not in rules(monitor)


def test_counters_snapshot_and_alert_text():
    monitor, _ = make()
    monitor.record_request(200)
    monitor.record_request(500)
    assert monitor.snapshot()["requests"] == 2 and monitor.snapshot()["http_5xx"] == 1
    for _ in range(3):
        monitor.record_request(500)
    assert str(rules(monitor)["server_errors"]).startswith("[ALERT] Backend returning errors")
