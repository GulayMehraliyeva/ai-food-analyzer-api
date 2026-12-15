#!/usr/bin/env python3
"""Watchdog for the AI Food Analyzer backend (proposal section 4). Standard library only.

Every WATCHDOG_INTERVAL seconds (default 30) it

  1. calls GET /api/v1/health. If that fails WATCHDOG_FAILURES times in a row (default 3) it sends
        [ALERT] Food Analyzer backend is down since HH:MM
     and later [INFO] ... is back up when the backend answers again.
  2. while the backend is up, reads GET /api/v1/monitoring (admin token) and forwards every active
     rule the backend evaluated itself (HTTP 5xx bursts, database errors, slow analyses, AI failures,
     USDA problems, unknown meals). The same alert is repeated at most every ALERT_COOLDOWN seconds.

Alerts go to the console, to ALERT_LOG_FILE, to the configured inbox and, if ALERT_WEBHOOK_URL is set, to a Slack/Discord
compatible incoming webhook (both are free). Configuration is by environment variable:

  WATCHDOG_BASE_URL   default http://localhost:8000/api/v1
  WATCHDOG_TOKEN      default admin-token
  WATCHDOG_INTERVAL   default 30      WATCHDOG_FAILURES  default 3
  ALERT_COOLDOWN      default 600     ALERT_LOG_FILE     default alerts.log
  ALERT_WEBHOOK_URL   optional
  ALERT_INBOX_URL     independent local notification receiver (Compose sets this)

Run:  python scripts/watchdog.py        (add --once for a single check, useful for cron)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime


def http_get_json(url: str, headers: dict | None = None, timeout: float = 5.0):
    """Return (status code, parsed JSON or None). Raises OSError on network problems."""
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, body = exc.code, exc.read()
    except urllib.error.URLError as exc:
        raise OSError(str(exc.reason)) from None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


class Watchdog:
    def __init__(self, base_url, token, notify, fetch=http_get_json, clock=time.time,
                 failures_to_alert=3, cooldown=600.0):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.notify = notify
        self.fetch = fetch
        self.clock = clock
        self.failures_to_alert = failures_to_alert
        self.cooldown = cooldown
        self.consecutive_failures = 0
        self.down_since = None
        self.down_alert_sent = False
        self._last_sent = {}

    # -- 1. is the backend up? ------------------------------------------------------------
    def _health_ok(self) -> bool:
        try:
            status, body = self.fetch(f"{self.base_url}/health")
        except OSError:
            return False
        return status == 200 and isinstance(body, dict) and body.get("success") is True

    def check_once(self) -> None:
        if not self._health_ok():
            if self.consecutive_failures == 0:
                self.down_since = self.clock()
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.failures_to_alert and not self.down_alert_sent:
                since = datetime.fromtimestamp(self.down_since).strftime("%H:%M")
                self.down_alert_sent = self.notify(f"[ALERT] Food Analyzer backend is down since {since}; metric: consecutive failed health checks; value: {self.consecutive_failures}; threshold: >= {self.failures_to_alert}") is not False
            return

        if self.down_alert_sent:
            self.notify("[INFO] Food Analyzer backend is back up")
        self.consecutive_failures, self.down_since, self.down_alert_sent = 0, None, False
        self._check_backend_rules()

    # -- 2. rules evaluated by the backend ---------------------------------------------------
    def _check_backend_rules(self) -> None:
        try:
            status, body = self.fetch(
                f"{self.base_url}/monitoring", {"Authorization": f"Bearer {self.token}"}
            )
        except OSError:
            return
        if status != 200 or not isinstance(body, dict):
            self._send_once("watchdog-token", f"[WARNING] Watchdog cannot read /monitoring (HTTP {status}); check WATCHDOG_TOKEN")
            return
        for alert in body.get("data", {}).get("alerts", []):
            message = f"[{alert.get('level', 'ALERT')}] {alert.get('message', '')}"
            if alert.get("metric"):
                message += f" | Metric: {alert['metric']} | Value: {alert['value']} | Threshold: {alert['threshold']}"
            self._send_once(alert.get("rule", "?"), message)

    def _send_once(self, key: str, message: str) -> None:
        now = self.clock()
        last = self._last_sent.get(key)
        if last is None or now - last >= self.cooldown:
            if self.notify(message) is not False:
                self._last_sent[key] = now


def make_notifier(log_file: str, webhook_url: str | None, inbox_url=None, inbox_token=None):
    def notify(message: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}"
        print(line, flush=True)
        try:
            with open(log_file, "a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as exc:
            print(f"(could not write {log_file}: {exc})", flush=True)
        delivered = True
        if inbox_url:
            request = urllib.request.Request(inbox_url, data=json.dumps({"message": message}).encode(), headers={"Content-Type":"application/json", "Authorization":f"Bearer {inbox_token}"})
            try:
                with urllib.request.urlopen(request, timeout=5) as response:
                    delivered = response.status == 201
            except OSError:
                delivered = False
                print("Notification inbox delivery failed; will retry active rules.", flush=True)
        if webhook_url:
            payload = json.dumps({"content": message} if "/api/webhooks/" in webhook_url else {"text": message}).encode("utf-8")
            request = urllib.request.Request(webhook_url, data=payload, headers={"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(request, timeout=5).close()
            except (OSError, urllib.error.URLError) as exc:
                print(f"(webhook failed: {type(exc).__name__})", flush=True)
        return delivered

    return notify


def main(argv) -> int:
    env = os.environ.get
    watchdog = Watchdog(
        env("WATCHDOG_BASE_URL", "http://localhost:8000/api/v1"),
        env("WATCHDOG_TOKEN", "admin-token"),
        make_notifier(env("ALERT_LOG_FILE", "alerts.log"), env("ALERT_WEBHOOK_URL"), env("ALERT_INBOX_URL"), env("WATCHDOG_TOKEN")),
        failures_to_alert=int(env("WATCHDOG_FAILURES", "3")),
        cooldown=float(env("ALERT_COOLDOWN", "600")),
    )
    interval = float(env("WATCHDOG_INTERVAL", "30"))
    print(f"Watchdog started: {watchdog.base_url} every {interval:g} s", flush=True)
    while True:
        watchdog.check_once()
        if "--once" in argv:
            return 0
        time.sleep(interval)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(0)
