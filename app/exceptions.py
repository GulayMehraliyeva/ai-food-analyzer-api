"""Domain exceptions. Pure Python; the routers translate them into API error responses."""


class StoreUnavailable(Exception):
    """The meal history database could not be reached or a write failed."""


class UploadError(Exception):
    """An uploaded image is not acceptable. `kind` is empty | too_large | unsupported."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


class AiProviderError(Exception):
    """The vision-language model could not be called (timeout, HTTP error, bad key)."""


class AiSchemaError(Exception):
    """The vision-language model answered, but not in the expected JSON schema (FR-02)."""


class NutritionUnavailable(Exception):
    """The nutrition source (USDA FoodData Central) is down, slow or rate-limited (FR-09)."""

    def __init__(self, message: str, rate_limited: bool = False):
        super().__init__(message)
        self.message = message
        self.rate_limited = rate_limited


class NutritionNotFound(Exception):
    """The nutrition source has no data for one or more ingredient names."""

    def __init__(self, names):
        super().__init__(", ".join(names))
        self.names = list(names)
