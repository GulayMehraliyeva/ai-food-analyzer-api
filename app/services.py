"""The shared service objects used by the routers: settings, AI provider and nutrition service.

Created from environment variables at import time (mock providers by default) and rebuilt by
`services.configure(...)`. Tests replace `services.ai` / `services.nutrition` with fakes.
"""

from app.ai.providers import build_ai_provider, GeminiProvider
from app.ai.food_matching import GeminiFoodMatcher
from app.monitoring import monitor
from app.nutrition_service import MockNutritionProvider, NutritionService, UsdaNutritionProvider
from app.settings import Settings


class Services:
    def __init__(self, settings: Settings | None = None):
        self.configure(settings or Settings.from_env())

    def configure(self, settings: Settings) -> None:
        self.settings = settings
        monitor.usda_rate_limit_warning = settings.usda_rate_limit_warning
        self.ai = build_ai_provider(settings)
        if settings.nutrition_provider == "usda":
            provider = UsdaNutritionProvider(settings.usda_api_key, settings.usda_timeout_seconds, monitor,
                                             semantic_matcher=GeminiFoodMatcher(self.ai) if isinstance(self.ai, GeminiProvider) else None)
        else:
            provider = MockNutritionProvider()
        self.nutrition = NutritionService(provider, settings.nutrition_cache_ttl_seconds)

    async def aclose(self) -> None:
        for part in (self.ai, getattr(self.nutrition, "provider", None)):
            closer = getattr(part, "aclose", None)
            if closer is not None:
                await closer()


services = Services()
