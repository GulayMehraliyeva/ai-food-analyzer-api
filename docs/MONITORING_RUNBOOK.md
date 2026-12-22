# Monitoring and alerting — operations runbook

The app collects counters from real backend operations; the watchdog polls health and monitoring every 10 seconds by default in Compose. The administrator sees active rules and rolling metric values. A separate notification service receives authenticated HTTP POSTs from the watchdog and persists receipts in SQLite (separate from the application PostgreSQL database). It is reachable only on the host loopback at http://localhost:8081. The receiver shows operational messages, not user photos, credentials or individual meal records. The optional external Slack/Discord webhook is additional, not required for the local inbox. Do not expose the inbox on a public interface without access controls.

## Metrics and response steps

| Category | Metric | Normal threshold | Reason | Response |
|---|---|---|---|---|
| System | HTTP 5xx count over 60 s | ≥3 | Repeated server failures indicate service disruption. | Check backend logs and `/health`; identify failing stage, inspect database/model/USDA reachability, fix underlying issue, verify successful requests. |
| Business | Successful identified meal analyses saved in last 5 min | ≥30 | A burst of completed meals indicates demand that may require extra capacity. | Inspect throughput, AI latency and USDA quota; confirm meals are persisted; plan capacity/rate limits if sustained. |
| AI | AI recognition failure rate over 10 min | >10%, minimum 5 calls | Frequent model errors prevent reliable food recognition. | Check Google API model access, quota and model errors; test a known food photo; confirm valid structured response and recover service. |
| System | Consecutive failed health checks | ≥3 polls | Repeated failures indicate loss of service. | Check container status, networking and logs; restore health; verify recovery message. |
| System | Database errors in last 5 min | ≥1 | Storage failures risk losing meal history. | Check PostgreSQL logs, connection and credentials; do not delete volumes; verify persistence. |
| System | Mean analysis time over 5 min | >15 s | Original proposal targets 15 seconds. | Compare cold/warm cache and model inference latency; document target misses. |
| Dependency | USDA failures over 5 min | ≥5 | Repeated lookup errors prevent trustworthy nutrition results. | Inspect USDA service/quota; verify retry and safe failure behavior; do not invent values. |
| Dependency | USDA remaining requests | ≤100 by default | Low quota risks upcoming lookup failures. | Monitor rate headers; reduce unnecessary requests and use cache. |
| Business/AI quality | Unknown share in last 20 completed uploads | >50%, minimum 10 | High unknown share suggests recognition or input-quality problems. | Inspect non-sensitive test examples, measure recognition quality and revise input guidance. |

The volume threshold is a configurable engineering policy, not a measured production capacity limit. All rolling counters reset when the backend restarts. The notification inbox persists its latest 1,000 receipts. Rules are throttled by rule ID for 600 s and retried on failed inbox delivery while active. No claim of guaranteed delivery during simultaneous outages.

## Live demonstration (no restart during presentation)

1. **Before the demo**, add `SAVED_MEAL_ALERT_THRESHOLD=1` to `.env`, and set `WATCHDOG_INTERVAL=10`. This is a deliberately lowered demonstration threshold on a real business metric; explain that normal is 30. Do not simulate success or inject fake counters.
2. Start the Docker stack beforehand (`docker compose up --build -d`). Create a real admin if needed (`docker compose exec backend python -m scripts.create_admin`). Open user and admin in separate browser profiles. Open http://localhost:8081 in a separate tab and keep it visible.
3. Before presenting, verify all containers, a known photo, login and notification delivery. To allow a new demonstration alert after rehearsal, restart the backend and watchdog **before** the presentation (or wait for rule cooldown and window to expire). The inbox retains prior notifications, so note timestamps. Do not restart during the demo.
4. During the live demo, upload a known recognizable food photograph through the normal UI and get a real saved meal (not unknown). While the watchdog polls, show history/edit/dashboard. Admin panel → Monitoring displays the business metric at or above 1 and its threshold. Open the inbox and show the **new** timestamped receipt. Expected content: `Metric: Successful meal analyses saved in 5m | Value: 1 | Threshold: >= 1` (value may be higher if multiple meals are saved). This is a genuine alert from a real transaction under the demo configuration.
5. If receipt does not arrive, do not claim it did. Check `docker compose logs watchdog --tail=100` and `docker compose logs notification --tail=100`. Check metric reached threshold and token matches. For optional external delivery, configure `ALERT_WEBHOOK_URL` privately before startup and confirm actual notification in the chosen Slack/Discord channel; external receipt is not verified by this archive.
6. After presentation, restore `SAVED_MEAL_ALERT_THRESHOLD=30` and recreate backend/watchdog outside the presentation. Keep the logs privately for evidence.

Local inbox is a separate receiving service, not just the backend active-alert list. If your instructor specifically requires third-party notification, configure and demonstrate Slack/Discord instead of relying only on the local inbox. Never commit the webhook URL.
