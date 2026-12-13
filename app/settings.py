"""Runtime configuration read from environment variables (see .env.example).

AI_PROVIDER / NUTRITION_PROVIDER default to "auto": the real services are used as soon as a key is
configured (Gemini or DeepSeek for the photo, USDA FoodData Central for nutrition). Only when no key is set
does the AI fall back to the offline mock. USDA's public DEMO_KEY is used if a real AI is configured
without a USDA key (rate limited; get a free key for real use).
"""

import os
from dataclasses import dataclass, replace

from app.limits import DEFAULT_MAX_UPLOAD_BYTES

AI_PROVIDERS = ("auto", "mock", "gemini", "deepseek")
NUTRITION_PROVIDERS = ("auto", "mock", "usda")
USDA_DEMO_KEY = "DEMO_KEY"


def _bool(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _number(env, name, default, cast):
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return cast(raw)
    except ValueError:
        raise ValueError(f"Environment variable {name} must be a number, got {raw!r}.") from None


def _choice(env, name, default, allowed):
    value = (env.get(name) or default).strip().lower()
    if value not in allowed:
        raise ValueError(f"Environment variable {name} must be one of {', '.join(allowed)}, got {value!r}.")
    return value


@dataclass(frozen=True)
class Settings:
    database_url: str | None = None
    seed_demo_data: bool = True

    ai_provider: str = "mock"
    ai_timeout_seconds: float = 12.0
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    gemini_fallback_models: tuple = ("gemini-3.5-flash-lite",)
    deepseek_api_key: str | None = None
    deepseek_model: str = "deepseek-flash"
    deepseek_base_url: str = "https://api.deepseek.com"

    nutrition_provider: str = "mock"
    usda_api_key: str | None = None
    usda_timeout_seconds: float = 8.0
    usda_rate_limit_warning: int = 100
    nutrition_cache_ttl_seconds: int = 24 * 60 * 60    # FR-07: default 24 hours

    analysis_timeout_seconds: float = 15.0              # FR-06
    upload_dir: str = "uploads"
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES    # FR-10
    cors_origins: tuple = ("http://localhost:5173", "http://localhost:3000")

    @classmethod
    def from_env(cls, env=None) -> "Settings":
        env = os.environ if env is None else env
        origins = env.get("CORS_ORIGINS")
        settings = cls(
            database_url=(env.get("DATABASE_URL") or "").strip() or None,
            seed_demo_data=_bool(env.get("SEED_DEMO_DATA"), True),
            ai_provider=_choice(env, "AI_PROVIDER", "auto", AI_PROVIDERS),
            ai_timeout_seconds=_number(env, "AI_TIMEOUT_SECONDS", 12.0, float),
            gemini_api_key=(env.get("GEMINI_API_KEY") or "").strip() or None,
            gemini_model=(env.get("GEMINI_MODEL") or "gemini-3.1-flash-lite").strip(),
            gemini_fallback_models=tuple(
                m.strip() for m in (env.get("GEMINI_FALLBACK_MODELS") or "gemini-3.5-flash-lite").split(",") if m.strip()
            ),
            deepseek_api_key=(env.get("DEEPSEEK_API_KEY") or "").strip() or None,
            deepseek_model=(env.get("DEEPSEEK_MODEL") or "deepseek-flash").strip(),
            deepseek_base_url=(env.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").strip().rstrip("/"),
            nutrition_provider=_choice(env, "NUTRITION_PROVIDER", "auto", NUTRITION_PROVIDERS),
            usda_api_key=(env.get("USDA_API_KEY") or "").strip() or None,
            usda_timeout_seconds=_number(env, "USDA_TIMEOUT_SECONDS", 8.0, float),
            usda_rate_limit_warning=_number(env, "USDA_RATE_LIMIT_WARNING", 100, int),
            nutrition_cache_ttl_seconds=_number(env, "NUTRITION_CACHE_TTL_SECONDS", 24 * 60 * 60, int),
            analysis_timeout_seconds=_number(env, "ANALYSIS_TIMEOUT_SECONDS", 15.0, float),
            upload_dir=(env.get("UPLOAD_DIR") or "uploads").strip(),
            max_upload_bytes=_number(env, "MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES, int),
            cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()) if origins else cls.cors_origins,
        )
        return settings.resolved()

    def resolved(self) -> "Settings":
        """Turn "auto" into a concrete provider based on which keys are present."""
        ai = self.ai_provider
        if ai == "auto":
            if self.gemini_api_key:
                ai = "gemini"
            elif self.deepseek_api_key:
                ai = "deepseek"
            else:
                ai = "mock"
        nutrition, usda_key = self.nutrition_provider, self.usda_api_key
        if nutrition == "auto":
            if usda_key or ai in ("gemini", "deepseek"):
                nutrition = "usda"
            else:
                nutrition = "mock"
        if nutrition == "usda" and not usda_key:
            usda_key = USDA_DEMO_KEY
        return replace(self, ai_provider=ai, nutrition_provider=nutrition, usda_api_key=usda_key)
