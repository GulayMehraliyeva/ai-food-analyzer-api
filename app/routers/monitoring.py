"""GET /api/v1/monitoring: active alerts and counters (read by scripts/watchdog.py). Admin only."""

from fastapi import APIRouter, Depends

from app.auth import User, get_current_user
from app.config import API_PREFIX
from app.errors import ApiError, ErrorCode, success_response
from app.monitoring import monitor
from app.services import services
from app.store import store

router = APIRouter(prefix=API_PREFIX, tags=["System"])


@router.get("/monitoring", summary="Active alerts and counters (admin)")
async def get_monitoring(user: User = Depends(get_current_user)):
    if not user.is_admin:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Only an administrator can read monitoring data.")
    alerts = [a.to_dict() for a in monitor.evaluate()]
    nutrition = services.nutrition
    data = {
        "alerts": alerts,
        "counters": monitor.snapshot(),
        "metrics": monitor.rubric_metrics(),
        "performance": monitor.performance(),
        "databaseStatus": "ok" if await store.ping() else "error",
        "nutritionCache": {
            "hits": nutrition.cache_hits,
            "providerCalls": nutrition.provider_calls,
            "ttlSeconds": nutrition.ttl_seconds,
        },
        "providers": {
            "ai": getattr(services.ai, "name", "unknown"),
            "aiModel": getattr(services.ai, "model", None),
            "nutrition": getattr(nutrition.provider, "name", "unknown"),
            "storage": store.kind,
        },
    }
    return success_response(f"{len(alerts)} active alert(s).", data)
