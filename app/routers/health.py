import time

from fastapi import APIRouter

from app.config import API_PREFIX, API_VERSION
from app.errors import success_response
from app.exceptions import StoreUnavailable
from app.services import services
from app.store import store, utc_now_iso

router = APIRouter(prefix=API_PREFIX, tags=["System"])
_STARTED = time.monotonic()


@router.get("/health", summary="Health check")
async def health():
    """Public liveness check polled by the watchdog every 30 s.

    Always answers 200 while the API process is up. `database` tells whether the history
    database answers; if it does not, `status` is "degraded" and the monitor records a database error.
    """
    database_ok = await store.ping()
    try:
        meals = await store.count() if database_ok else None
    except StoreUnavailable:
        database_ok, meals = False, None
    return success_response(
        "API is running." if database_ok else "API is running, but the database is not reachable.",
        {
            "status": "ok" if database_ok else "degraded",
            "version": API_VERSION,
            "time": utc_now_iso(),
            "uptimeSeconds": int(time.monotonic() - _STARTED),
            "database": store.kind,
            "databaseStatus": "ok" if database_ok else "error",
            "mealsInStore": meals,
            "aiProvider": services.settings.ai_provider,
            "aiModel": getattr(services.ai, "model", None),
            "nutritionProvider": services.settings.nutrition_provider,
            "storage": (
                "in-memory mock data (resets on restart)" if store.kind == "in-memory" else "PostgreSQL (persistent)"
            ),
        },
    )
