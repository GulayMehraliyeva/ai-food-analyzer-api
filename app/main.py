import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app import db, accounts
from app.config import API_PREFIX, PROJECT_NAME
from app.errors import register_exception_handlers
from app.monitoring import monitor
from app.routers import accounts as auth_routes
from app.routers import admin, analyze, greeting, health, meals, monitoring
from app.services import services
from app.store import MemoryMealStore, store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)   # do not log request URLs of outgoing API calls
logger = logging.getLogger("food_analyzer")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start-up: connect to PostgreSQL when DATABASE_URL is set. Shut-down: close connections."""
    settings = services.settings
    if os.getenv("FOOD_LIVE_MODE") == "true":
        accounts.secret()
        if not settings.database_url or settings.ai_provider != "gemini" or not settings.gemini_api_key or settings.nutrition_provider != "usda" or settings.usda_api_key in (None, "DEMO_KEY") or settings.seed_demo_data:
            raise RuntimeError("Live mode requires PostgreSQL, configured Google AI provider, and USDA credentials, and no demo seed data.")
        if len(os.getenv("WATCHDOG_TOKEN", "")) < 32:
            raise RuntimeError("Configure a private WATCHDOG_TOKEN of at least 32 characters.")
    pool = None
    app.state.account_pool = None
    app.state.auth_buckets = {}
    analyze.clear_drafts()
    if settings.database_url:
        pool = await db.create_pool(settings.database_url)
        await db.init_schema(pool)
        await pool.execute(accounts.SCHEMA)
        app.state.account_pool = pool
        await pool.execute("CREATE TABLE IF NOT EXISTS nutrition_cache_v7 (cache_key TEXT PRIMARY KEY, facts JSONB NOT NULL, expires_at TIMESTAMPTZ NOT NULL)")
        services.nutrition.pool = pool
        if settings.seed_demo_data:
            await db.seed_demo_data(pool)
        store.use(db.PostgresMealStore(pool))
        logger.info("Meal history stored in PostgreSQL.")
    else:
        logger.info("DATABASE_URL is not set: using in-memory mock data (resets on restart).")
    logger.info("AI provider: %s | nutrition provider: %s", settings.ai_provider, settings.nutrition_provider)
    try:
        yield
    finally:
        analyze.clear_drafts()
        await services.aclose()
        if pool is not None:
            await pool.close()
            store.use(MemoryMealStore())


app = FastAPI(
    title=f"{PROJECT_NAME} API",
    version="1.0.0",
    description=(
        "REST API of the AI Food Analyzer: upload a meal photo, get ingredients, calories and macros. "
        "Register or sign in at /api/v1/auth to obtain a JWT Bearer access token."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(services.settings.cors_origins),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Location"],
)


@app.middleware("http")
async def count_requests(request: Request, call_next):
    """Feed the monitor: every response status (for the HTTP 5xx rule) and unhandled exceptions."""
    try:
        response = await call_next(request)
    except Exception:
        monitor.record_request(500)
        raise
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith(API_PREFIX + "/admin") or request.url.path.startswith(API_PREFIX + "/auth") or request.url.path.startswith(API_PREFIX + "/meals") or request.url.path.startswith(API_PREFIX + "/analysis-drafts") or request.url.path in (API_PREFIX + "/analyze", API_PREFIX + "/monitoring"):
        response.headers["Cache-Control"] = "no-store"
    monitor.record_request(response.status_code)
    return response


register_exception_handlers(app)
app.include_router(auth_routes.router)
app.include_router(admin.router)
app.include_router(greeting.router)
app.include_router(health.router)
app.include_router(monitoring.router)
app.include_router(analyze.router)
app.include_router(meals.router)


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url=f"{API_PREFIX}/greeting")
