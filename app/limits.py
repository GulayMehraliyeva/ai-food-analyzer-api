"""Shared limits and enums. Pure Python (no framework imports) so every layer can use it."""

MEAL_TYPES = ("breakfast", "lunch", "dinner", "snack")
MEAL_STATUSES = ("analyzed", "unknown")

MAX_INGREDIENTS = 10          # FR-06: meals of up to 10 ingredients
MAX_GRAMS = 2000
INGREDIENT_NAME_MIN = 2
INGREDIENT_NAME_MAX = 50
TITLE_MIN = 3
TITLE_MAX = 100
NOTES_MAX = 500

DEFAULT_MAX_UPLOAD_BYTES = 5 * 1024 * 1024   # FR-10: JPEG or PNG up to 5 MB
