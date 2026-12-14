"""POST /api/v1/analyze: upload a meal photo and get ingredients plus nutrition (FR-01 ... FR-10)."""

import asyncio
import logging
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.ai.schema import parse_ai_response
from app.auth import User, get_current_user
from app.config import API_PREFIX
from app.errors import ApiError, ErrorCode, success_response, validation_error
from app.exceptions import (
    AiProviderError,
    AiSchemaError,
    NutritionUnavailable,
    StoreUnavailable,
    UploadError,
)
from app.limits import MEAL_TYPES, NOTES_MAX, TITLE_MAX, TITLE_MIN, MAX_GRAMS
from app.monitoring import monitor
from app.nutrition import AiEstimate, UsdaFacts, normalize_name, analyze_ingredients, ingredient_nutrition
from app.routers.meals import nutrition_unavailable, lookup_facts
from app.services import services
from app.store import store
from app.uploads import save_image, validate_image, optimize_image
from app.validation import validate_meal_body

logger = logging.getLogger("food_analyzer.analyze")

router = APIRouter(prefix=API_PREFIX, tags=["Analysis"])


def infer_meal_type(moment: datetime) -> str:
    hour = moment.hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 22:
        return "dinner"
    return "snack"


def _validate_form(title, meal_type, notes) -> tuple:
    errors = []
    if title is not None:
        title = title.strip() or None
    if title is not None and not (TITLE_MIN <= len(title) <= TITLE_MAX):
        errors.append({"field": "title", "message": f"title must contain between {TITLE_MIN} and {TITLE_MAX} characters."})
    if meal_type is not None:
        meal_type = meal_type.strip() or None
    if meal_type is not None and meal_type not in MEAL_TYPES:
        errors.append({"field": "mealType", "message": f"mealType must be one of: {', '.join(MEAL_TYPES)}."})
    if notes is not None:
        notes = notes.strip() or None
    if notes is not None and len(notes) > NOTES_MAX:
        errors.append({"field": "notes", "message": f"notes must contain at most {NOTES_MAX} characters."})
    if errors:
        raise validation_error(errors)
    return title, meal_type, notes


def _upload_error(exc: UploadError) -> ApiError:
    if exc.kind == "too_large":
        return ApiError(413, ErrorCode.PAYLOAD_TOO_LARGE, exc.message)
    if exc.kind == "unsupported":
        return ApiError(415, ErrorCode.UNSUPPORTED_MEDIA_TYPE, exc.message)
    return validation_error([{"field": "image", "message": exc.message}])


async def _recognise(data: bytes, mime: str, hints=None):
    """Call the vision model and validate its answer. Counts every call for monitoring."""
    try:
        raw = await services.ai.analyze_image(data, mime, hints=hints) if hints and getattr(services.ai,"name","") == "gemini" else await services.ai.analyze_image(data, mime)
    except AiProviderError as exc:
        monitor.record_ai_call(False)
        logger.warning("AI provider error: %s", exc)
        raise ApiError(502, ErrorCode.AI_UNAVAILABLE, "The AI service is not available right now. Please try again later.") from None
    try:
        analysis = parse_ai_response(raw)
    except AiSchemaError as exc:
        monitor.record_ai_call(False)
        logger.warning("AI answer rejected: %s", exc)
        raise ApiError(
            502,
            ErrorCode.AI_INVALID_RESPONSE,
            "The AI returned an answer that could not be used. Please try again or use another photo.",
        ) from None
    monitor.record_ai_call(True)
    return analysis


async def _nutrition_for(ingredients: list[dict], estimates: dict | None = None) -> dict:
    """USDA facts for every ingredient. If USDA has no record, the AI's own per-100 g estimate is used
    (marked "ai-estimate"). A USDA outage still fails the whole analysis, so totals are never partial (FR-09)."""
    if not ingredients:
        return {}
    try:
        found, missing = await services.nutrition.lookup_partial(i["name"] for i in ingredients)
    except NutritionUnavailable as exc:
        raise nutrition_unavailable(exc) from None
    estimates = estimates or {}
    unresolved = []
    for name in missing:
        if name in estimates:
            found[name] = AiEstimate(estimates[name])
            logger.info("No USDA record for %r: using the AI estimate %s", name, estimates[name])
        else:
            unresolved.append(name)
    if unresolved:
        details = [
            {"field": f"ingredients[{i}].name", "message": f"'{item['name']}' had no suitable nutrition match."}
            for i, item in enumerate(ingredients)
            if normalize_name(item["name"]) in set(unresolved)
        ]
        raise ApiError(
            422,
            ErrorCode.NUTRITION_NOT_FOUND,
            "No suitable USDA record or valid AI estimate was available for: " + ", ".join(unresolved) + ". Totals were not calculated.",
            details=details,
        )
    return found


@router.post("/analyze", status_code=201, summary="Analyze a meal photo")
async def analyze(
    image: UploadFile = File(..., description="JPEG or PNG photo of the meal, up to 5 MB."),
    title: str | None = Form(default=None, description="Optional meal title (default: chosen by the AI)."),
    mealType: str | None = Form(default=None, description="Optional: breakfast | lunch | dinner | snack."),
    notes: str | None = Form(default=None, description="Optional note, up to 500 characters."),
    review: bool = Form(default=False),
    allowAiEstimates: bool = Form(default=False, description="Legacy review API only; direct analysis always uses labelled fallback."),
    totalWeight: float | None = Form(default=None, gt=0, le=10000),
    plateDiameter: float | None = Form(default=None, ge=5, le=100),
    portionSize: str | None = Form(default=None, pattern="^(small|medium|large)$"),
    knownIngredients: str | None = Form(default=None, max_length=250),
    user: User = Depends(get_current_user),
):
    settings = services.settings
    title, meal_type, notes = _validate_form(title, mealType, notes)

    data = await image.read(settings.max_upload_bytes + 1)
    try:
        info = validate_image(data, settings.max_upload_bytes)
    except UploadError as exc:
        raise _upload_error(exc) from None

    started = time.monotonic()
    stage = "ai"
    hints = {k:v for k,v in {"plateDiameterCm":plateDiameter,"portionSize":portionSize,"knownIngredients":knownIngredients,"measuredTotalGrams":totalWeight}.items() if v is not None}
    try:
        async with asyncio.timeout(settings.analysis_timeout_seconds):
            ai_data, ai_mime = data, info.mime
            if getattr(services.ai, "name", "") == "gemini":
                try:
                    ai_data, ai_mime = await asyncio.to_thread(optimize_image, data)
                except UploadError as exc:
                    raise _upload_error(exc) from None
            analysis = await _recognise(ai_data, ai_mime, hints)
            if totalWeight and analysis.ingredients:
                total = sum(i["grams"] for i in analysis.ingredients)
                for item in analysis.ingredients:
                    scaled = round(item["grams"] * totalWeight / total, 2)
                    if not 0 < scaled <= MAX_GRAMS:
                        raise validation_error([{"field":"totalWeight", "message":"Weight is incompatible with estimated portions."}])
                    item["grams"] = scaled
            stage = "nutrition"
            if review:
                try:
                    facts, missing = await services.nutrition.lookup_partial(i["name"] for i in analysis.ingredients)
                except NutritionUnavailable as exc:
                    raise nutrition_unavailable(exc) from None
            else:
                # Direct analysis always prefers USDA and automatically uses validated AI estimates.
                facts = await _nutrition_for(analysis.ingredients, analysis.estimates)
            now = datetime.now(timezone.utc).replace(microsecond=0)
            fields = {
                "title": title or analysis.title or f"Meal analysis {now:%Y-%m-%d %H:%M}",
                "mealType": meal_type or analysis.meal_type or infer_meal_type(now),
                "eatenAt": now.isoformat().replace("+00:00", "Z"),
                "imagePath": f"uploads/{user.id}/pending.jpg",
                "notes": notes,
                "ingredients": analysis.ingredients,
            }
            # Keep an optimized, metadata-free copy in live mode. Tests retain their fixtures.
            if getattr(services.ai, "name", "") == "gemini":
                data, info = ai_data, validate_image(ai_data, settings.max_upload_bytes)
            if review:
                return _create_draft(user, fields, data, info, facts, missing,
                                     analysis.estimates if allowAiEstimates else {})
            stage = "save"
            meal = await _save(user, fields, data, info, facts)
            monitor.record_upload_result(meal["status"] == "unknown")

            message = (
                "Meal analyzed and saved."
                if meal["status"] == "analyzed"
                else "The meal could not be identified (status: unknown). It was saved without nutrition totals."
            )
            return success_response(message, meal, status_code=201, headers={"Location": f"{API_PREFIX}/meals/{meal['id']}"})

    except TimeoutError:
        if stage == "ai":
            monitor.record_ai_call(False)
        raise ApiError(
            504,
            ErrorCode.ANALYSIS_TIMEOUT,
            f"The analysis took longer than {settings.analysis_timeout_seconds:g} seconds. Please try again.",
        ) from None
    finally:
        monitor.record_analysis_time(time.monotonic() - started)



# Short-lived, private, bounded review sessions; only confirmed meals enter PostgreSQL.
_DRAFT_TTL = 900
_drafts = OrderedDict()


def clear_drafts():
    _drafts.clear()


def _prune_drafts():
    now = time.monotonic()
    for key in list(_drafts):
        if not _drafts[key]["busy"] and _drafts[key]["expires"] <= now:
            _drafts.pop(key, None)


def _facts_payload(facts):
    value = {"per100g": dict(zip(("calories", "protein", "carbs", "fat"), facts))}
    if isinstance(facts, UsdaFacts):
        value.update(source="usda", fdcId=facts.fdc_id, matchedDescription=facts.description,
                     dataType=facts.data_type, matchScore=facts.score)
    elif isinstance(facts, AiEstimate):
        value["source"] = "ai-estimate"
    else:
        value["source"] = "test-data"
    return value


def _create_draft(user, fields, data, info, facts, missing, estimates):
    _prune_drafts()
    # One pending draft per account; do not evict a draft being saved.
    for key, draft in list(_drafts.items()):
        if draft["owner"] == user.id and not draft["busy"]:
            _drafts.pop(key)
    if len(_drafts) >= 32:
        oldest = next((key for key, draft in _drafts.items() if not draft["busy"]), None)
        if oldest is None:
            raise ApiError(503, ErrorCode.SERVICE_UNAVAILABLE, "Too many reviews in progress. Try again shortly.")
        _drafts.pop(oldest)
    key = uuid.uuid4().hex
    provider_candidates = getattr(services.nutrition.provider, "review_candidates", {})
    candidates = {name: list(provider_candidates.get(name, [])) for name in missing}
    rows = []
    for ingredient in fields["ingredients"]:
        name = normalize_name(ingredient["name"])
        row = dict(ingredient)
        row["nutrition"] = _facts_payload(facts[name]) if name in facts else None
        row["candidates"] = [_facts_payload(candidate) for candidate in candidates.get(name, [])]
        row["aiEstimate"] = _facts_payload(AiEstimate(estimates[name])) if name in missing and name in estimates else None
        rows.append(row)
    _drafts[key] = dict(owner=user.id, fields=fields, data=data, info=info, facts=facts,
                        candidates=candidates, estimates=estimates, expires=time.monotonic()+_DRAFT_TTL, busy=False)
    return success_response("Review ingredients and estimated quantities before saving.", {
        "draftId": key, "title": fields["title"], "mealType": fields["mealType"], "ingredients": rows,
        "expiresIn": _DRAFT_TTL, "missing": missing,
    })


async def _save(user, fields, data, info, facts):
    settings = services.settings
    stored_path = await asyncio.to_thread(save_image, settings.upload_dir, user.id, data, info)
    fields = dict(fields, imagePath=stored_path)
    try:
        return await store.create(user.id, fields, facts)
    except BaseException:
        Path(settings.upload_dir, user.id, Path(stored_path).name).unlink(missing_ok=True)
        raise


class ReviewIngredient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=50)
    grams: float = Field(gt=0, le=MAX_GRAMS, allow_inf_nan=False)
    confidence: float = Field(ge=0, le=1, allow_inf_nan=False)
    selectedFdcId: int | None = Field(default=None, gt=0)
    useAiEstimate: StrictBool = False


class ReviewBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ingredients: list[ReviewIngredient] = Field(max_length=10)


@router.post("/analysis-drafts/{draft_id}/save", status_code=201, summary="Confirm and save reviewed meal")
async def save_review(draft_id: str, body: ReviewBody, user: User = Depends(get_current_user)):
    _prune_drafts()
    draft = _drafts.get(draft_id)
    if not draft or draft["owner"] != user.id:
        raise ApiError(404, ErrorCode.NOT_FOUND, "Review expired or not found. Analyze the photo again.")
    if draft["busy"]:
        raise ApiError(409, ErrorCode.CONFLICT, "This review is already being saved.")
    draft["busy"] = True
    try:
        rows = [dict(name=i.name, grams=i.grams, confidence=i.confidence) for i in body.ingredients]
        fields = validate_meal_body(dict(draft["fields"], ingredients=rows), is_create=True)
        fields.pop("ownerId", None)
        original = {normalize_name(i["name"]): i for i in draft["fields"]["ingredients"]}
        facts = dict(draft["facts"])
        for item, row in zip(body.ingredients, fields["ingredients"]):
            name = normalize_name(item.name)
            # Never trust client-supplied nutritional values or FDC IDs outside the server's review candidates.
            if item.selectedFdcId is not None and item.useAiEstimate:
                raise validation_error([{"field":"ingredients", "message":"Choose just one nutrition source per ingredient."}])
            if item.selectedFdcId is not None:
                choice = next((c for c in draft["candidates"].get(name, []) if c.fdc_id == item.selectedFdcId), None)
                if choice is None:
                    raise validation_error([{"field":"ingredients", "message":"Choose an offered USDA record for this ingredient."}])
                facts[name] = choice
            if item.useAiEstimate:
                if name not in draft["estimates"] or name in draft["facts"]:
                    raise validation_error([{"field":"ingredients", "message":"No AI estimate is available for this ingredient."}])
                facts[name] = AiEstimate(draft["estimates"][name])
            if name in original:
                for field in ("preparation", "portionUncertainty"):
                    if field in original[name]:
                        row[field] = original[name][field]
        # Any changed or newly added food gets a fresh authoritative lookup.
        try:
            async with asyncio.timeout(services.settings.analysis_timeout_seconds):
                facts = await lookup_facts(fields["ingredients"], facts)
                meal = await _save(user, fields, draft["data"], draft["info"], facts)
        except TimeoutError:
            raise ApiError(504, ErrorCode.ANALYSIS_TIMEOUT, "Saving the reviewed meal timed out. Try again.") from None
        _drafts.pop(draft_id, None)
        monitor.record_upload_result(meal["status"] == "unknown")
        return success_response("Reviewed meal saved.", meal, status_code=201, headers={"Location": f"{API_PREFIX}/meals/{meal['id']}"})
    finally:
        draft["busy"] = False


@router.delete("/analysis-drafts/{draft_id}", summary="Discard unsaved review")
async def discard_review(draft_id: str, user: User = Depends(get_current_user)):
    _prune_drafts()
    draft = _drafts.get(draft_id)
    if not draft or draft["owner"] != user.id:
        raise ApiError(404, ErrorCode.NOT_FOUND, "Review expired or not found.")
    if draft["busy"]:
        raise ApiError(409, ErrorCode.CONFLICT, "Review is being saved.")
    _drafts.pop(draft_id, None)
    return success_response("Review discarded.", None)
