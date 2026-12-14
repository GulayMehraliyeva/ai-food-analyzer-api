"""Nutrition lookups: USDA FoodData Central (FR-03) with a TTL cache (FR-07) and concurrent lookups (FR-06).

`NutritionService.lookup_many` is the only entry point used by the routers. It returns per-100 g
facts for every ingredient name or raises, so partial totals are never produced (FR-09).
"""

import asyncio
import logging
import re
import math
import time
from collections.abc import Callable, Iterable

from app.exceptions import NutritionNotFound, NutritionUnavailable
from app.monitoring import Monitor, monitor as default_monitor
from app.nutrition import UsdaFacts, NUTRITION_PER_100G, is_known_ingredient, normalize_name

logger = logging.getLogger("food_analyzer.nutrition")

Per100g = tuple  # (kcal, protein g, carbohydrates g, fat g) per 100 g

USDA_SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"

# USDA nutrient numbers / ids for the four values we need.
_ENERGY = ("208", 1008)
_PROTEIN = ("203", 1003)
_FAT = ("204", 1004)
_CARBS = ("205", 1005)


class MockNutritionProvider:
    """Built-in table (app/nutrition.py). Used offline, in tests and in the Assignment 2 demo."""

    name = "mock"

    async def fetch(self, name: str) -> Per100g | None:
        return NUTRITION_PER_100G.get(normalize_name(name))

    def is_known(self, name: str) -> bool:
        return is_known_ingredient(name)


def _nutrient_value(nutrients: list, wanted: tuple, kcal_only: bool = False):
    number, nutrient_id = wanted
    for item in nutrients:
        if not isinstance(item, dict):
            continue
        item_number = str(item.get("nutrientNumber", ""))
        item_id = item.get("nutrientId")
        if (number and item_number == number) or item_id == nutrient_id:
            if kcal_only and str(item.get("unitName", "KCAL")).upper() != "KCAL":
                continue
            if not kcal_only and str(item.get("unitName", "G")).upper() != "G":
                continue
            value = item.get("value")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
    return None


# Normalize preparation synonyms without changing the nutritional values.
_PREP = {"steamed": "cooked", "boiled": "cooked", "roasted": "cooked",
         "baked": "cooked", "grilled": "cooked", "uncooked": "raw", "broiled": "cooked", "frozen": "frozen", "microwaved": "cooked", "stewed": "cooked", "poached": "cooked", "patties": "patty",
         "dried": "dry", "beans": "bean", "potatoes": "potato", "creamy": "cream"}
_STATE = {"cooked", "raw", "dry", "fried"}
_EXTRAS = {"flour", "powder", "chips", "crackers", "soup", "bread", "juice", "mix", "dehydrated", "freeze", "babyfood", "cereal", "snack", "cake", "cookie",
           "glutinous", "waxy", "raab", "rabe", "rapini", "chinese", "poppyseed", "roll", "patty", "nugget", "breaded", "stuffed", "sausage", "processed", "deli", "substitute"}


# Standard wording of USDA records that says nothing about a different food (not penalised when ranking).
_NEUTRAL = {"boiled", "drained", "without", "with", "salt", "unenriched", "enriched", "regular", "long", "grain",
            "medium", "short", "broiled", "microwaved", "skinless", "meat", "only", "separable",
            "trimmed", "all", "types", "as", "ingredient", "form", "includes", "solids", "liquid", "frozen", "fat",
            "mature", "seeds", "ns", "or", "and", "the", "of", "from", "table", "commercial", "commercially", "prepared", "ripe", "year", "round", "average"}


def _singular(word: str) -> str:
    """Crude singular form so that "tomatoes" matches "tomato" and "beans" matches "bean"."""
    if len(word) <= 3 or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "xes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def _tokens(text):
    return {_PREP.get(w, w) for w in map(_singular, re.findall(r"[a-z0-9]+", text.lower()))}


def clean_query(name: str) -> str:
    """Letters, digits and single spaces only: USDA's search answers HTTP 400 to some punctuation."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (name or "").lower())).strip()


def _query(name):
    name = clean_query(name)
    # Plain rice/pasta in a photographed meal means ready-to-eat unless specified.
    name = re.sub(r"\b(steamed|boiled|roasted|baked|grilled)\b", "cooked", name)
    name = re.sub(r"\bcreamy sauce\b", "cream sauce", name)
    words = _tokens(name)
    if words & {"rice", "pasta", "broccoli", "bean", "potato"} and not words & _STATE and not words & _EXTRAS:
        return name + " cooked"
    return name


def _canonical_food(name):
    """Only controlled aliases; never drop the identity of an arbitrary food."""
    words = _tokens(name)
    if "coleslaw" in words and not words - {"raw", "cream", "vegetable", "coleslaw", "salad", "cabbage", "carrot", "with", "dressing", "mayonnaise", "prepared"}:
        return "creamy coleslaw" if words & {"cream", "mayonnaise"} else "coleslaw"
    return name


def _preparation_compatible(name, description):
    """Do not substitute a clearly different state, cooking method or squash variety."""
    a, b = set(re.findall(r"[a-z]+", name.lower())), set(re.findall(r"[a-z]+", description.lower()))
    wanted, actual = _tokens(name), _tokens(description)
    produce = {"tomato", "cucumber", "onion", "pepper", "carrot", "lettuce", "spinach"}
    if wanted & produce and "fresh" in a and not wanted & {"cooked", "fried"}:
        if actual & {"cooked", "fried", "dry"} or "raw" not in actual:
            return False
    dry_heat = {"grilled", "roasted", "baked", "broiled"}
    moist_heat = {"stewed", "boiled", "steamed", "poached"}
    if (a & dry_heat and b & moist_heat) or (a & moist_heat and b & dry_heat):
        return False
    if "squash" in wanted:
        varieties = {"spaghetti", "butternut", "acorn", "kabocha", "zucchini", "delicata", "hubbard"}
        if (b & varieties) - a or (a & varieties) - b:
            return False
    return True


def _match_score(query, description):
    if not _preparation_compatible(query, description):
        return None
    query = _canonical_food(query)
    wanted, actual = _tokens(query), _tokens(description)
    if not wanted or not actual:
        return None
    if "fresh" in wanted and "raw" in actual and not wanted & {"cooked", "fried"}:
        wanted = (wanted - {"fresh"}) | {"raw"}
    core = wanted - _STATE
    # Coleslaw is a prepared dish, not a raw vegetable. Generic coleslaw is
    # an approximate reference; reject explicitly incompatible dressings.
    if "coleslaw" in core:
        if "coleslaw" not in actual or actual & {"dry", "powder", "mix", "vinegar", "nonfat", "fatfree", "light", "sandwich", "kit"}:
            return None
        if "cream" in core:
            core = core - {"cream"}
    if "bean" in core and "kidney" in core and "cooked" in wanted and "canned" in actual and not actual & {"raw", "dry"}:
        actual.add("cooked")
    # USDA uses 'meat and skin' and 'meat only' for chicken cuts.
    if "chicken" in core:
        cuts = {"breast", "thigh", "wing", "drumstick", "leg"}
        if (actual & cuts) - core and core & cuts:
            return None
        if actual & {"salad", "sauce", "sandwich", "stew", "soup", "breaded", "roll", "patty", "nugget", "rice", "pasta", "vegetable", "gravy", "batter"} - core:
            return None

    # White onion may be described simply as onion; preserve raw state.
    if "onion" in core and "white" in core and not actual & {"red", "yellow", "green"}:
        core = core - {"white"}
    if core & {"burrata", "halloumi"}:
        core = core - {"cheese"}
    if "halloumi" in core and "cooked" in wanted and not actual & _STATE:
        # Do not treat unprepared cheese as cooked automatically.
        return None
    if {"kidney", "bean"} <= core and not core & {"red", "white", "light", "dark"}:
        actual = actual - {"red", "white", "light", "dark"}
    if "rice" in core and (("brown" in wanted and "white" in actual) or ("white" in wanted and "brown" in actual)):
        return None
    if not core or not core <= actual:
        return None
    if (actual & _EXTRAS) - wanted:
        return None
    if core & {"chicken", "beef", "rice", "broccoli", "tomato", "potato", "onion"} and (actual & {"sauce", "dressing", "stew", "salad", "sandwich"}) - wanted:
        return None
    if "chicken" in core and "breast" in core and "skin" in actual and "without skin" not in description.lower() and not ("skin" in wanted and "skinless" not in wanted):
        return None
    if "skinless" in wanted and ("skin" in actual and "skinless" not in actual and "without skin" not in description.lower()):
        return None
    if "skinless" in wanted and "skinless" not in actual and "meat only" not in description.lower() and "without skin" not in description.lower():
        return None
    if "lean" in wanted and "lean" not in actual:
        return None
    if wanted & {"cooked", "fried"}:
        if actual & {"raw", "dry", "dehydrated"} or not (actual & (wanted & _STATE)):
            return None
    elif wanted & {"raw", "dry"} and not (actual & (wanted & _STATE)):
        return None
    if "fried" in actual and "fried" not in wanted:
        return None
    # Prefer fewer unrelated qualifiers and the requested cooking method.
    score = 100 - 4 * len(actual - wanted - _tokens(" ".join(_NEUTRAL)))
    if "coleslaw" in core and "cream" in wanted and not actual & {"cream", "mayonnaise"}:
        score -= 12
    if "kidney" in core and "canned" in actual and "canned" not in wanted:
        score -= 6
    if "chicken" in core and "skin" in actual and "skin" not in wanted:
        score -= 5
    methods = {"grilled", "roasted", "baked", "steamed", "boiled", "broiled"}
    method_wanted = set(query.lower().split()) & methods
    method_actual = set(re.findall(r"[a-z]+", description.lower())) & methods
    if method_wanted and method_actual and not method_wanted & method_actual:
        # Steaming and boiling plain vegetables are comparable moist-heat methods.
        if not (method_wanted <= {"steamed", "boiled"} and method_actual <= {"steamed", "boiled"}):
            score -= 8
    return max(0, score)


# Words that describe packaging, style or role but are rarely part of a USDA food name.
_MODIFIERS = {"canned", "tinned", "fresh", "based", "sauce", "dressing", "homemade", "seasoned", "marinated",
              "sliced", "chopped", "diced", "mixed", "whole", "small", "large", "lean", "spicy", "pink", "creamy",
              "cream", "dip", "topping", "side", "serving", "piece", "pieces"}


def query_variants(name: str) -> list[str]:
    """Search texts to try in order: the exact name, then the name without descriptive words, then its last two words."""
    cleaned = clean_query(name)
    canonical = _canonical_food(cleaned)
    words = canonical.split()
    stripped = [w for w in words if w not in _MODIFIERS] or words
    candidates = [canonical, " ".join(stripped)]
    tokens = _tokens(canonical)
    if "coleslaw" in tokens:
        candidates = ["coleslaw", "coleslaw with dressing", canonical]
    elif {"chicken", "thigh"} <= tokens and "cooked" in tokens:
        candidates = ["chicken thigh cooked", "chicken thigh roasted", canonical, "chicken thigh"]
    elif {"chicken", "breast"} <= tokens and "cooked" in tokens:
        candidates = ["chicken breast cooked", canonical, "chicken breast roasted"]
    if tokens in ({"raw", "tomato"}, {"fresh", "tomato"}):
        candidates += ["tomatoes raw", "tomatoes"]
    if tokens in ({"raw", "cucumber"}, {"fresh", "cucumber"}):
        candidates += ["cucumber raw", "cucumber"]
    # USDA descriptions often start with the food rather than its preparation.
    if _tokens(cleaned) & {"broccoli", "bean"} and "cooked" in _tokens(cleaned):
        base = re.sub(r"\b(cooked|steamed|boiled|roasted|baked|grilled)\b", "", cleaned).strip()
        candidates.insert(0, f"{base} cooked")
        candidates.insert(1, f"{base} boiled drained")
    if len(stripped) > 2:
        candidates.append(" ".join(stripped[-2:]))
    variants = []
    for text in candidates:
        query = clean_query(text) if text.endswith(" roasted") or text.endswith(" boiled drained") else _query(text)
        if query and query not in variants:
            variants.append(query)
    return variants


def rank_usda_search(payload: dict, query: str | None = None, *, require_macros=False) -> list[UsdaFacts]:
    """Rank relevant food records, never use an unrelated first hit in live lookups."""
    foods = payload.get("foods") if isinstance(payload, dict) else None
    if not isinstance(foods, list):
        return []
    candidates = []
    for food in foods:
        nutrients = food.get("foodNutrients") if isinstance(food, dict) else None
        if not isinstance(nutrients, list):
            continue
        description = food.get("description", "")
        score = _match_score(query, description) if query else 0
        if score is None or (query and score < 65):
            continue
        kcal = _nutrient_value(nutrients, _ENERGY, kcal_only=True)
        if kcal is None:
            kcal = _nutrient_value(nutrients, ("", 2048), kcal_only=True) if any(n.get("nutrientId") == 2048 for n in nutrients if isinstance(n, dict)) else None
        if kcal is None:
            kcal = _nutrient_value(nutrients, ("", 2047), kcal_only=True) if any(n.get("nutrientId") == 2047 for n in nutrients if isinstance(n, dict)) else None
        if kcal is None:
            continue
        macros = [_nutrient_value(nutrients, n) for n in (_PROTEIN, _CARBS, _FAT)]
        if (query or require_macros) and any(v is None for v in macros):
            continue
        facts = (kcal, *(v if v is not None else 0.0 for v in macros))
        if not all(math.isfinite(v) and v >= 0 for v in facts) or kcal > 900 or any(v > 100 for v in facts[1:]) or sum(facts[1:]) > 105:
            continue
        data_type = food.get("dataType")
        if query and data_type == "Branded":
            score -= 8
        if query and data_type == "Foundation" and "cooked" in _tokens(query):
            score -= 2
        if query and score < 65:
            continue
        candidates.append((score, food, facts))
    candidates.sort(key=lambda c: c[0], reverse=True)
    return [UsdaFacts(facts, food.get("fdcId"), food.get("description"), food.get("dataType"), score)
            for score, food, facts in candidates]


def parse_usda_search(payload: dict, query: str | None = None) -> Per100g | None:
    """Best conservative automatic match; keep intermediate candidates for review separately."""
    ranked = rank_usda_search(payload, query)
    return choose_match(ranked, query)


def choose_match(ranked, query):
    if not ranked:
        return None
    best = ranked[0]
    # All candidates have already passed identity, preparation and nutrient guards.
    # Accept conservative equivalents automatically; do not require a review.
    if query and best.score < 75:
        return None
    if query:
        # Similar accepted records may differ in fat content or preparation.
        # Keep a real record, select deterministically and label uncertainty.
        peers = [r for r in ranked if best.score - r.score <= 4]
        if any(abs(best[0] - r[0]) > max(35, best[0] * .25) for r in peers):
            energies = sorted(r[0] for r in peers)
            midpoint = (energies[(len(energies)-1)//2] + energies[len(energies)//2]) / 2
            best = min(peers, key=lambda r: (-r.score, abs(r[0] - midpoint), str(r.fdc_id), r.description or ""))
            best = UsdaFacts(tuple(best), best.fdc_id, best.description, best.data_type, min(best.score, 90))
        logger.info("USDA match: %s -> %s (FDC %s), per 100g: %s", query, best.description, best.fdc_id, tuple(best))
    return best



def semantic_compatible(name, description):
    """Hard vetoes before the AI sees a candidate. The AI can assess synonyms,
    but cannot override incompatible preparation, cuts, varieties or food forms.
    """
    if not _preparation_compatible(name, description):
        return False
    wanted, actual = _tokens(_canonical_food(name)), _tokens(description)
    if not actual or (actual & _EXTRAS) - wanted:
        return False
    salad = "salad" in wanted or "coleslaw" in wanted
    if salad:
        if not actual & {"salad", "coleslaw"}:
            return False
        if wanted & {"cream", "mayonnaise", "dressing"}:
            if actual & {"vinegar", "nonfat", "fatfree", "light"} or "without dressing" in description.lower():
                return False
            if not actual & {"cream", "mayonnaise", "dressing", "coleslaw"}:
                return False
        if (actual & {"chicken", "tuna", "egg", "potato", "pasta", "rice", "beef", "pork", "fruit"}) - wanted:
            return False
    else:
        if "cooked" in wanted or "fried" in wanted:
            if actual & {"raw", "dry", "dehydrated"} or not actual & {"cooked", "fried", "canned"}:
                return False
        if "raw" in wanted and ("raw" not in actual or actual & {"cooked", "fried", "dry"}):
            return False
        if "dry" in wanted and "dry" not in actual:
            return False
        if ("fried" in wanted) != ("fried" in actual):
            return False
        if (actual & {"salad", "sauce", "dressing", "sandwich", "stew", "soup"}) - wanted:
            return False
    for group in ({"chicken", "beef", "pork", "turkey", "lamb", "salmon", "tuna"},
                  {"breast", "thigh", "wing", "drumstick", "leg"},
                  {"brown", "white"} if "rice" in wanted else set()):
        if wanted & group and (not wanted & group <= actual or (actual & group) - wanted):
            return False
    if "skinless" in wanted and not ("skinless" in actual or "meat only" in description.lower() or "without skin" in description.lower()):
        return False
    return True


def semantic_candidates(name, records):
    unique = {}
    for r in records:
        if type(r.fdc_id) is int and r.fdc_id > 0 and isinstance(r.description, str) and semantic_compatible(name, r.description):
            unique.setdefault(r.fdc_id, r)
    # Prefer lexical overlap; keep USDA order as tie-breaker.
    wanted = _tokens(name)
    return sorted(unique.values(), key=lambda r: -len(wanted & _tokens(r.description)))[:18]


def semantic_choice(answer, candidates):
    if not isinstance(answer, dict) or type(answer.get("fdcId")) is not int:
        return None
    for r in candidates:
        if r.fdc_id == answer["fdcId"]:
            # A semantic equivalent is always displayed as approximate, not a verified exact match.
            return UsdaFacts(tuple(r), r.fdc_id, r.description, r.data_type, 74)
    return None

class UsdaNutritionProvider:
    name = "usda"

    def __init__(self, api_key: str | None, timeout: float = 8.0, monitor: Monitor = default_monitor, client=None, semantic_matcher=None):
        self.api_key = api_key
        self.timeout = timeout
        self.monitor = monitor
        self._client = client
        self._slots = asyncio.Semaphore(4)
        self.review_candidates = {}
        self.semantic_matcher = semantic_matcher

    def _get_client(self):
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient()
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request(self, params: dict):
        import httpx

        # The key travels in a header (not the URL) so it never ends up in request logs.
        headers = {"X-Api-Key": self.api_key}
        try:
            async with self._slots:
                return await self._get_client().post(USDA_SEARCH_URL, json=params, headers=headers, timeout=self.timeout)
        except httpx.TimeoutException:
            self.monitor.record_usda_call(False)
            raise NutritionUnavailable("The nutrition service did not answer in time.") from None
        except httpx.HTTPError as exc:
            self.monitor.record_usda_call(False)
            logger.warning("USDA request failed: %s", type(exc).__name__)
            raise NutritionUnavailable("The nutrition service could not be reached.") from None

    async def fetch(self, name: str) -> Per100g | None:
        """Per-100 g facts for the ingredient, or None. Descriptive words are dropped step by step if nothing matches."""
        if not self.api_key:
            self.monitor.record_usda_call(False)
            raise NutritionUnavailable("The nutrition service is not configured (USDA_API_KEY is missing).")
        key = normalize_name(name)
        variants = query_variants(key)
        criterion = key if _tokens(key) & _STATE or "fresh" in key.split() else _query(key)
        collected = []
        semantic_records = []
        self.review_candidates.pop(key, None)
        for query in variants[:2 if self.semantic_matcher else 3]:
            facts = await self._search(query, match_query=criterion, collected=collected, semantic_records=semantic_records)
            if facts is not None:
                return facts
            logger.info("USDA: no match for %r, trying a simpler query.", query)
        if self.semantic_matcher:
            candidates = semantic_candidates(criterion, semantic_records)
            answer = await self.semantic_matcher(criterion, candidates)
            chosen = semantic_choice(answer, candidates)
            if chosen is not None:
                logger.info("USDA semantic match: %s -> %s (FDC %s)", key, chosen.description, chosen.fdc_id)
                return chosen
            proposed = answer.get("queries", []) if isinstance(answer, dict) else []
            if not isinstance(proposed, list):
                proposed = []
            # Bounded search expansion; original criterion is retained throughout.
            extra = []
            for text in proposed[:2] + variants[2:3]:
                if isinstance(text, str) and 0 < len(text) <= 100:
                    q = clean_query(text)
                    if q and q not in variants[:2] and q not in extra:
                        extra.append(q)
            # Include branded records in the final expanded search only.
            if not extra and variants:
                extra = [variants[0]]
            for q in extra[:2]:
                facts = await self._search(q, all_types=True, match_query=criterion, collected=collected, semantic_records=semantic_records)
                if facts is not None:
                    return facts
            candidates = semantic_candidates(criterion, semantic_records)
            if candidates:
                answer = await self.semantic_matcher(criterion, candidates, allow_queries=False)
                chosen = semantic_choice(answer, candidates)
                if chosen is not None:
                    logger.info("USDA semantic match: %s -> %s (FDC %s)", key, chosen.description, chosen.fdc_id)
                    return chosen
        else:
            # Last resort: also search branded products (for example halloumi, hummus, regional foods).
            for query in variants[:2]:
                facts = await self._search(query, all_types=True, match_query=criterion, collected=collected, semantic_records=semantic_records)
                if facts is not None:
                    return facts
        if collected:
            if len(self.review_candidates) >= 256:
                self.review_candidates.pop(next(iter(self.review_candidates)))
            unique = {r.fdc_id: r for r in sorted(collected, key=lambda r: r.score) if r.fdc_id is not None}
            self.review_candidates[key] = sorted(unique.values(), key=lambda r: r.score, reverse=True)[:5]
        return None

    async def _search(self, query: str, all_types: bool = False, match_query: str | None = None, collected=None, semantic_records=None) -> Per100g | None:
        params = {"query": query, "pageSize": 50 if all_types else 40}
        if not all_types:
            params["dataType"] = ["Foundation", "SR Legacy", "Survey (FNDDS)"]
        response = await self._request(params)
        if response.status_code in (502, 503, 504):
            self.monitor.record_usda_call(False)
            logger.warning("USDA transient HTTP %s; retrying once", response.status_code)
            await asyncio.sleep(0.2)
            response = await self._request(params)
        if response.status_code == 400:
            # Retry once with a plainer request (first three words, no data-type filter) before giving up.
            logger.warning("USDA rejected query %r (HTTP 400)", query)
            self.monitor.record_usda_call(False)
            response = await self._request({"query": " ".join(query.split()[:3]), "pageSize": 40})

        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining is not None and remaining.isdigit():
            self.monitor.record_usda_rate_limit(int(remaining))

        if response.status_code == 429:
            self.monitor.record_usda_call(False)
            raise NutritionUnavailable("The nutrition service rate limit was reached. Try again later.", rate_limited=True)
        if response.status_code != 200:
            self.monitor.record_usda_call(False)
            logger.warning("USDA returned HTTP %s", response.status_code)
            raise NutritionUnavailable("The nutrition service returned an error.")

        try:
            payload = response.json()
        except ValueError:
            self.monitor.record_usda_call(False)
            raise NutritionUnavailable("The nutrition service returned an unreadable answer.") from None
        self.monitor.record_usda_call(True)
        if semantic_records is not None and self.semantic_matcher:
            semantic_records.extend(rank_usda_search(payload, require_macros=True))
        ranked = rank_usda_search(payload, match_query or query)
        if collected is not None:
            collected.extend(ranked[:5])
        return choose_match(ranked, match_query or query)


class NutritionService:
    """Cache + concurrent lookups on top of a provider."""

    def __init__(self, provider, ttl_seconds: int = 24 * 60 * 60, clock: Callable[[], float] = time.monotonic):
        self.provider = provider
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._cache: dict[str, tuple[float, Per100g]] = {}
        self.cache_hits = 0
        self.provider_calls = 0
        self.pool = None
        self._inflight = {}
        self._waiters = {}

    def name_checker(self) -> Callable[[str], bool] | None:
        """A synchronous "is this ingredient known?" check, only for providers that can answer it offline."""
        return getattr(self.provider, "is_known", None)

    def clear_cache(self) -> None:
        self._cache.clear()

    async def _lookup_one(self, key: str) -> Per100g | None:
        entry = self._cache.get(key)
        if entry is not None and self._clock() < entry[0]:
            self.cache_hits += 1
            return entry[1]
        if entry is not None:
            self._cache.pop(key, None)
        # Share identical in-flight lookups; cancel the task when its last waiter leaves.
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.create_task(self._load(key))
            self._inflight[key] = task
        self._waiters[key] = self._waiters.get(key, 0) + 1
        try:
            return await asyncio.shield(task)
        finally:
            self._waiters[key] -= 1
            if self._waiters[key] == 0:
                self._waiters.pop(key, None)
                self._inflight.pop(key, None)
                if not task.done():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

    async def _load(self, key):
        import json
        if self.pool is not None and self.ttl_seconds > 0:
            try:
                row = await self.pool.fetchrow("SELECT * FROM nutrition_cache_v7 WHERE cache_key=$1 AND expires_at>now()", key)
                if row:
                    value = row["facts"]
                    value = json.loads(value) if isinstance(value, str) else value
                    facts = UsdaFacts(value["values"], value["fdcId"], value["description"], value["dataType"], value["score"])
                    self.cache_hits += 1
                    self._cache[key] = (self._clock() + max(0, row["expires_at"].timestamp() - time.time()), facts)
                    return facts
            except Exception:
                logger.warning("Persistent nutrition cache read failed")
        self.provider_calls += 1
        facts = await self.provider.fetch(key)
        if facts is not None and self.ttl_seconds > 0:
            self._cache[key] = (self._clock() + self.ttl_seconds, facts)
            if self.pool is not None and isinstance(facts, UsdaFacts):
                try:
                    value = dict(values=list(facts), fdcId=facts.fdc_id, description=facts.description, dataType=facts.data_type, score=facts.score)
                    await self.pool.execute("INSERT INTO nutrition_cache_v7(cache_key,facts,expires_at) VALUES($1,$2::jsonb,now()+$3*interval '1 second') ON CONFLICT(cache_key) DO UPDATE SET facts=EXCLUDED.facts,expires_at=EXCLUDED.expires_at", key, value, float(self.ttl_seconds))
                except Exception:
                    logger.warning("Persistent nutrition cache write failed")
        return facts

    async def lookup_partial(self, names: Iterable[str]) -> tuple[dict[str, Per100g], list[str]]:
        """Look up all names at once (asyncio.gather). Returns ({name: per-100 g facts}, [names with no record]).

        Raises NutritionUnavailable if the source failed for any name (an outage never yields partial totals).
        """
        keys = list(dict.fromkeys(normalize_name(n) for n in names))
        results = await asyncio.gather(*(self._lookup_one(k) for k in keys), return_exceptions=True)

        for result in results:
            if isinstance(result, NutritionUnavailable):
                raise result
        for result in results:
            if isinstance(result, BaseException):
                if isinstance(result, asyncio.CancelledError):
                    raise result
                logger.error("Unexpected nutrition lookup error: %s", type(result).__name__)
                raise NutritionUnavailable("The nutrition service failed unexpectedly.")

        missing = [key for key, result in zip(keys, results) if result is None]
        found = {key: result for key, result in zip(keys, results) if result is not None}
        return found, missing

    async def lookup_many(self, names: Iterable[str]) -> dict[str, Per100g]:
        """Like lookup_partial, but raises NutritionNotFound if any name has no record (no partial result)."""
        found, missing = await self.lookup_partial(names)
        if missing:
            raise NutritionNotFound(missing)
        return found
