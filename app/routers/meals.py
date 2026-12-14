"""CRUD endpoints for the main resource: meals (analyzed meal records)."""

import asyncio
import os
from pathlib import PurePosixPath
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app import accounts
from app.auth import User, can_access, get_current_user
from app.config import API_PREFIX
from app.errors import ApiError, ErrorCode, success_response, validation_error
from app.exceptions import NutritionUnavailable
from app.nutrition import AiEstimate, UsdaFacts, normalize_name
from app.services import services
from app.store import store
from app.uploads import resolve_image_path
from app.validation import read_json_object, validate_list_query, validate_meal_body

router = APIRouter(prefix=f"{API_PREFIX}/meals", tags=["Meals"])

_MEAL_BODY_EXAMPLE = {
    "title": "Chicken salad",
    "mealType": "lunch",
    "eatenAt": "2026-11-18T13:05:00Z",
    "imagePath": "uploads/user-a/chicken-salad.jpg",
    "notes": "Homemade",
    "ingredients": [
        {"name": "chicken breast", "grams": 120, "confidence": 0.93},
        {"name": "lettuce", "grams": 60, "confidence": 0.81},
        {"name": "tomato", "grams": 80, "confidence": 0.77},
    ],
}
_OPENAPI_BODY = {
    "requestBody": {
        "required": True,
        "content": {"application/json": {"example": _MEAL_BODY_EXAMPLE}},
    }
}


def nutrition_unavailable(exc: NutritionUnavailable) -> ApiError:
    """USDA is down, slow or rate limited: 503 when rate limited, otherwise 502 (FR-09)."""
    return ApiError(
        503 if exc.rate_limited else 502,
        ErrorCode.NUTRITION_UNAVAILABLE,
        f"{exc.message} No nutrition totals were calculated.",
    )


def stored_estimates(meal: dict) -> dict:
    """Per-100 g values of ingredients that were estimated by the AI when the meal was analyzed (USDA had no record)."""
    result = {}
    for item in meal.get("ingredients", []):
        if item.get("source") in ("ai-estimate", "usda") and item.get("grams"):
            factor = 100 / item["grams"]
            values = tuple(item["per100g"][key] if item.get("per100g") else item[key] * factor for key in ("calories", "protein", "carbs", "fat"))
            result[normalize_name(item["name"])] = (AiEstimate(values) if item["source"] == "ai-estimate" else UsdaFacts(values, item.get("fdcId"), item.get("matchedDescription"), item.get("dataType"), item.get("matchScore")))
    return result


async def lookup_facts(ingredients: list[dict], fallback: dict | None = None) -> dict:
    """Per-100 g nutrition for every ingredient, or a 400 / 502 / 503 error (never partial totals).

    `fallback` holds earlier AI estimates of this meal, reused when USDA still has no record for the same name.
    """
    if not ingredients:
        return {}
    fallback = fallback or {}
    try:
        found, missing = await services.nutrition.lookup_partial(i["name"] for i in ingredients if normalize_name(i["name"]) not in fallback)
        found.update({normalize_name(i["name"]): fallback[normalize_name(i["name"])] for i in ingredients if normalize_name(i["name"]) in fallback})
    except NutritionUnavailable as exc:
        raise nutrition_unavailable(exc) from None
    fallback = fallback or {}
    unresolved = []
    for name in missing:
        if name in fallback:
            found[name] = AiEstimate(fallback[name])
        else:
            unresolved.append(name)
    if unresolved:
        details = [
            {"field": f"ingredients[{index}].name", "message": f"'{item['name'].strip()}' was not found in the nutrition database."}
            for index, item in enumerate(ingredients)
            if normalize_name(item["name"]) in set(unresolved)
        ]
        raise validation_error(details)
    return found


def _not_found(meal_id: str) -> ApiError:
    return ApiError(404, ErrorCode.NOT_FOUND, f"Meal '{meal_id}' was not found.")


async def _get_accessible_meal(meal_id: str, user: User) -> dict:
    """Return the meal, or 404 if it does not exist OR belongs to someone else.

    We deliberately answer 404 (not 403) for other users' meals so that a regular
    user cannot discover which meal IDs exist. See docs/API.md.
    """
    meal = await store.get(meal_id)
    if meal is None or not can_access(user, meal):
        raise _not_found(meal_id)
    return meal


def _check_photo_owner(path, owner_id):
    if os.getenv("FOOD_LIVE_MODE") != "true":
        return
    parts = PurePosixPath(path).parts
    if len(parts) != 3 or parts[:2] != ("uploads", owner_id) or ".." in parts or "\\" in path:
        raise ApiError(403, ErrorCode.FORBIDDEN, "A meal may reference only a photo in its owner's upload folder.")


async def _ensure_not_duplicate(owner_id: str, fields: dict, exclude_id: str | None = None):
    duplicate = await store.find_duplicate(owner_id, fields["title"], fields["eatenAt"], exclude_id)
    if duplicate:
        raise ApiError(
            409,
            ErrorCode.CONFLICT,
            f"A meal titled '{fields['title']}' at {fields['eatenAt']} already exists ({duplicate['id']}). "
            "Change the title or time, or update the existing meal.",
        )


_SORT_KEYS = {
    "eatenAt": lambda m: m["eatenAt"],
    "createdAt": lambda m: (m["createdAt"], m["id"]),
    "calories": lambda m: m["totals"]["calories"],
}


@router.get("", summary="List meals")
async def list_meals(
    user: User = Depends(get_current_user),
    page: str | None = Query(default=None, description="Page number, starts at 1 (default 1)."),
    perPage: str | None = Query(default=None, description="Items per page, 1-50 (default 10)."),
    mealType: str | None = Query(default=None, description="breakfast | lunch | dinner | snack"),
    status: str | None = Query(default=None, description="analyzed | unknown"),
    ownerId: str | None = Query(default=None, description="Admin only: filter by account ID."),
    sort: str | None = Query(default=None, description="eatenAt | -eatenAt (default) | calories | -calories | createdAt | -createdAt"),
    search: str | None = Query(default=None, max_length=100),
    start: str | None = Query(default=None, max_length=40),
    end: str | None = Query(default=None, max_length=40),
):
    q = validate_list_query(page, perPage, mealType, status, ownerId, sort)

    if q["ownerId"] and not user.is_admin and q["ownerId"] != user.id:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Only an administrator can list meals of other users.")

    meals = [m for m in await store.all() if can_access(user, m)]
    if q["ownerId"]:
        meals = [m for m in meals if m["ownerId"] == q["ownerId"]]
    if q["mealType"]:
        meals = [m for m in meals if m["mealType"] == q["mealType"]]
    if q["status"]:
        meals = [m for m in meals if m["status"] == q["status"]]

    if search:
        needle = search.strip().lower()
        meals = [m for m in meals if needle in m["title"].lower() or any(needle in i["name"].lower() for i in m["ingredients"])]
    start_at, end_at = _date_range(start, end)
    meals = [m for m in meals if _in_range(m, start_at, end_at)]
    key = q["sort"].lstrip("-")
    meals.sort(key=_SORT_KEYS[key], reverse=q["sort"].startswith("-"))

    total = len(meals)
    start = (q["page"] - 1) * q["perPage"]
    page_items = meals[start : start + q["perPage"]]
    meta = {
        "total": total,
        "page": q["page"],
        "perPage": q["perPage"],
        "totalPages": (total + q["perPage"] - 1) // q["perPage"],
    }
    return success_response(f"{len(page_items)} meal(s) returned.", page_items, meta=meta)


def _date_range(start, end):
    def parse(value):
        if value is None:
            return None
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if result.tzinfo is None:
                raise ValueError
            return result.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            raise validation_error([{"field":"dateRange", "message":"Use ISO dates with time zones."}]) from None
    lower, upper = parse(start), parse(end)
    if lower and upper and lower >= upper:
        raise validation_error([{"field":"dateRange","message":"Start must be before end."}])
    return lower, upper


def _in_range(meal, start, end):
    value = datetime.fromisoformat(meal["eatenAt"].replace("Z", "+00:00"))
    return (start is None or value >= start) and (end is None or value < end)


@router.get("/summary", summary="Personal nutrition summary for a date interval")
async def summary(start: str | None = Query(default=None, max_length=40), end: str | None = Query(default=None, max_length=40), user: User = Depends(get_current_user)):
    lower, upper = _date_range(start, end)
    # Admins also see only their own totals here.
    meals = [m for m in await store.all() if m["ownerId"] == user.id and _in_range(m, lower, upper)]
    analyzed = [m for m in meals if m["status"] == "analyzed"]
    totals = {k:round(sum(m["totals"][k] for m in analyzed), 1) for k in ("calories", "protein", "carbs", "fat")}
    return success_response("Personal nutrition summary.", {"totals":totals, "mealCount":len(meals), "unknownCount":len(meals)-len(analyzed),
        "estimatedMealCount":sum(any(i.get("source")=="ai-estimate" for i in m["ingredients"]) for m in analyzed),
        "recentMeals":sorted(meals,key=lambda m:m["eatenAt"],reverse=True)[:5]})


@router.get("/{meal_id}", summary="Get one meal")
async def get_meal(meal_id: str, user: User = Depends(get_current_user)):
    meal = await _get_accessible_meal(meal_id, user)
    return success_response("Meal retrieved successfully.", meal)


@router.post("", status_code=201, summary="Create a meal analysis", openapi_extra=_OPENAPI_BODY)
async def create_meal(request: Request, user: User = Depends(get_current_user)):
    body = await read_json_object(request)
    fields = validate_meal_body(body, is_create=True, known_name=services.nutrition.name_checker())

    owner_id = fields.pop("ownerId") or user.id
    if owner_id != user.id and not user.is_admin:
        raise ApiError(403, ErrorCode.FORBIDDEN, "You can only create meals for your own account.")

    if request.app.state.account_pool is not None and owner_id != user.id:
        if not await accounts.query(request.app.state.account_pool, "SELECT * FROM accounts WHERE id=$1", owner_id):
            raise ApiError(400, ErrorCode.VALIDATION_ERROR, "Owner account does not exist.")
    _check_photo_owner(fields["imagePath"], owner_id)
    await _ensure_not_duplicate(owner_id, fields)
    facts = await lookup_facts(fields["ingredients"])
    meal = await store.create(owner_id, fields, facts)
    message = "Meal created successfully." if meal["status"] == "analyzed" else (
        "Meal saved, but no ingredients were recognised (status: unknown)."
    )
    return success_response(message, meal, status_code=201, headers={"Location": f"{API_PREFIX}/meals/{meal['id']}"})


@router.put("/{meal_id}", summary="Replace a meal", openapi_extra=_OPENAPI_BODY)
async def update_meal(meal_id: str, request: Request, user: User = Depends(get_current_user)):
    existing = await _get_accessible_meal(meal_id, user)
    body = await read_json_object(request)
    previous = stored_estimates(existing)
    checker = services.nutrition.name_checker()
    fields = validate_meal_body(body, is_create=False, known_name=(lambda name: normalize_name(name) in previous or checker(name)) if checker else None)
    fields.pop("ownerId")

    _check_photo_owner(fields["imagePath"], existing["ownerId"])
    await _ensure_not_duplicate(existing["ownerId"], fields, exclude_id=meal_id)
    facts = await lookup_facts(fields["ingredients"], stored_estimates(existing))
    meal = await store.replace(meal_id, fields, facts)
    return success_response("Meal updated successfully. Nutrition totals were recalculated.", meal)


@router.delete("/{meal_id}", summary="Delete a meal")
async def delete_meal(meal_id: str, user: User = Depends(get_current_user)):
    await _get_accessible_meal(meal_id, user)
    await store.delete(meal_id)
    return success_response(f"Meal '{meal_id}' deleted successfully.", None)


@router.get("/{meal_id}/image", summary="Get the photo of a meal", response_class=FileResponse)
async def get_meal_image(meal_id: str, user: User = Depends(get_current_user)):
    """Return the uploaded photo. Same ownership rules as the meal itself (404 for other users' meals)."""
    meal = await _get_accessible_meal(meal_id, user)
    _check_photo_owner(meal["imagePath"], meal["ownerId"])
    path = await asyncio.to_thread(resolve_image_path, services.settings.upload_dir, meal["imagePath"])
    if path is None:
        raise ApiError(404, ErrorCode.IMAGE_NOT_FOUND, f"No photo is stored for meal '{meal_id}'.")
    return FileResponse(path)
