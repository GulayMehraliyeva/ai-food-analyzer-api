import threading
import math
import time
from collections import Counter, deque
from dataclasses import asdict, dataclass

# Thresholds taken from the proposal's alert table.
SERVER_ERROR_COUNT = 3            # 3 or more HTTP 5xx ...
SERVER_ERROR_WINDOW = 60          # ... within 1 minute
DB_ERROR_WINDOW = 300             # any failed history write / connection check in the last 5 minutes
SLOW_ANALYSIS_SECONDS = 15.0      # average analysis time above 15 s ...
SLOW_ANALYSIS_WINDOW = 300        # ... over 5 minutes
AI_FAILURE_RATE = 0.10            # more than 10% of VLM calls fail ...
AI_FAILURE_WINDOW = 600           # ... over the last 10 minutes ...
AI_MIN_CALLS = 5                  # ... with at least 5 calls
USDA_FAILURE_COUNT = 5            # 5 USDA failures ...
USDA_FAILURE_WINDOW = 300         # ... in 5 minutes
USDA_RATE_LIMIT_WINDOW = 3600     # rate-limit header is considered fresh for 1 hour
UNKNOWN_WINDOW = 20               # the last 20 uploads ...
UNKNOWN_RATE = 0.50               # ... more than 50% unknown
UNKNOWN_MIN_SAMPLES = 10          # (needs at least 10 uploads before this rule can fire)

_KEEP_SECONDS = 3600


@dataclass(frozen=True)
class Alert:
    rule: str
    level: str      # ALERT | WARNING | INFO
    message: str

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        return f"[{self.level}] {self.message}"


class Monitor:
    def __init__(self, clock=time.time, usda_rate_limit_warning: int = 100):
        self._clock = clock
        self._lock = threading.Lock()
        self.usda_rate_limit_warning = usda_rate_limit_warning
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._http_5xx = deque()        # (timestamp, status)
            self._analysis_times = deque()  # (timestamp, seconds)
            self._ai_calls = deque()        # (timestamp, ok)
            self._usda_calls = deque()      # (timestamp, ok)
            self._db_errors = deque()       # timestamp
            self._recent_unknown = deque(maxlen=UNKNOWN_WINDOW)  # bool, newest last
            self._usda_remaining = None     # (timestamp, remaining requests)
            self.totals = Counter()

    # ------------------------------------------------------------------ recording
    def record_request(self, status_code: int) -> None:
        with self._lock:
            self.totals["requests"] += 1
            if status_code >= 500:
                self.totals["http_5xx"] += 1
                self._http_5xx.append((self._clock(), status_code))
            self._prune()

    def record_analysis_time(self, seconds: float) -> None:
        with self._lock:
            self.totals["analyses"] += 1
            self._analysis_times.append((self._clock(), float(seconds)))
            self._prune()

    def record_ai_call(self, ok: bool) -> None:
        with self._lock:
            self.totals["ai_calls"] += 1
            if not ok:
                self.totals["ai_failures"] += 1
            self._ai_calls.append((self._clock(), bool(ok)))
            self._prune()

    def record_usda_call(self, ok: bool) -> None:
        with self._lock:
            self.totals["usda_calls"] += 1
            if not ok:
                self.totals["usda_failures"] += 1
            self._usda_calls.append((self._clock(), bool(ok)))
            self._prune()

    def record_usda_rate_limit(self, remaining: int) -> None:
        with self._lock:
            self._usda_remaining = (self._clock(), int(remaining))

    def record_db_error(self) -> None:
        with self._lock:
            self.totals["db_errors"] += 1
            self._db_errors.append(self._clock())
            self._prune()

    def record_upload_result(self, unknown: bool) -> None:
        with self._lock:
            self.totals["uploads"] += 1
            if unknown:
                self.totals["unknown_meals"] += 1
            self._recent_unknown.append(bool(unknown))

    # ------------------------------------------------------------------ evaluation
    def _prune(self) -> None:
        cutoff = self._clock() - _KEEP_SECONDS
        for events in (self._http_5xx, self._analysis_times, self._ai_calls, self._usda_calls):
            while events and events[0][0] < cutoff:
                events.popleft()
        while self._db_errors and self._db_errors[0] < cutoff:
            self._db_errors.popleft()

    def evaluate(self) -> list[Alert]:
        """Return every alert whose rule is currently triggered."""
        now = self._clock()
        alerts: list[Alert] = []
        with self._lock:
            self._prune()

            codes = Counter(s for t, s in self._http_5xx if now - t <= SERVER_ERROR_WINDOW)
            if sum(codes.values()) >= SERVER_ERROR_COUNT:
                code, count = codes.most_common(1)[0]
                alerts.append(Alert(
                    "server_errors", "ALERT",
                    f"Backend returning errors: {sum(codes.values())} HTTP 5xx in the last minute "
                    f"(most common: {count} x HTTP {code})",
                ))

            if any(now - t <= DB_ERROR_WINDOW for t in self._db_errors):
                alerts.append(Alert("database", "ALERT", "Cannot save analysis history to PostgreSQL"))

            times = [s for t, s in self._analysis_times if now - t <= SLOW_ANALYSIS_WINDOW]
            if times and sum(times) / len(times) > SLOW_ANALYSIS_SECONDS:
                alerts.append(Alert(
                    "slow_analysis", "WARNING",
                    f"Meal analysis is slow (avg {sum(times) / len(times):.1f} s)",
                ))

            ai = [ok for t, ok in self._ai_calls if now - t <= AI_FAILURE_WINDOW]
            if len(ai) >= AI_MIN_CALLS:
                failed = sum(1 for ok in ai if not ok)
                if failed / len(ai) > AI_FAILURE_RATE:
                    alerts.append(Alert(
                        "ai_failures", "WARNING",
                        f"Ingredient recognition AI is failing ({round(100 * failed / len(ai))}% errors "
                        f"in the last {AI_FAILURE_WINDOW // 60} min)",
                    ))

            usda_failed = sum(1 for t, ok in self._usda_calls if not ok and now - t <= USDA_FAILURE_WINDOW)
            if usda_failed >= USDA_FAILURE_COUNT:
                alerts.append(Alert(
                    "usda_failures", "ALERT",
                    f"USDA FoodData Central is failing ({usda_failed} errors in the last "
                    f"{USDA_FAILURE_WINDOW // 60} minutes)",
                ))

            if self._usda_remaining is not None:
                seen_at, remaining = self._usda_remaining
                if now - seen_at <= USDA_RATE_LIMIT_WINDOW and remaining <= self.usda_rate_limit_warning:
                    alerts.append(Alert(
                        "usda_rate_limit", "WARNING",
                        f"USDA API rate limit is almost used up ({remaining} requests left)",
                    ))

            recent = list(self._recent_unknown)
            if len(recent) >= UNKNOWN_MIN_SAMPLES:
                unknown = sum(recent)
                if unknown / len(recent) > UNKNOWN_RATE:
                    alerts.append(Alert(
                        "unknown_meals", "INFO",
                        f"{unknown} of the last {len(recent)} uploads were not recognized as meals",
                    ))
        return alerts

    def increment(self, key):
        with self._lock:
            self.totals[key] += 1

    def performance(self):
        with self._lock:
            self._prune()
            values = sorted(s for _, s in self._analysis_times)
            return {"samples": len(values),
                    "averageSeconds": round(sum(values)/len(values), 3) if values else None,
                    "p95Seconds": round(values[math.ceil(.95*len(values))-1], 3) if values else None,
                    "within15Seconds": sum(v <= 15 for v in values),
                    "usdaRemaining": self._usda_remaining[1] if self._usda_remaining and self._clock()-self._usda_remaining[0] <= USDA_RATE_LIMIT_WINDOW else None}

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.totals)


# One shared monitor for the whole process.
monitor = Monitor()
