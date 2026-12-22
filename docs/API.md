# API — hosted Gemma edition

Base URL: `http://localhost:8000/api/v1` (direct API) or `http://localhost:8080/api/v1` (through nginx). Open Swagger UI at `http://localhost:8000/docs` after deployment.

Responses use `{"success":true,"message":"…","data":…}` or `{"success":false,"error":{"code":"…","message":"…","details":[…]}}`. Protected requests require `Authorization: Bearer <JWT>`. Live Docker mode never accepts the old Assignment 2 demo tokens.

| Method and endpoint | Purpose |
| --- | --- |
| POST `/auth/register` | JSON `name`, `email`, `password`; normal role only; returns a signed JWT and user |
| POST `/auth/login` | JSON `email`, `password`; returns JWT and user; authentication is rate-limited |
| GET `/auth/me` | Current database-backed account and role |
| GET `/health` | Public service and database status |
| GET `/admin/overview` | Administrator-only persistent account and meal totals |
| GET `/admin/users` | Administrator-only account list; `page`, `perPage`, `search`, `status` (`all`, `active`, `suspended`) |
| PATCH `/admin/users/{id}/status` | Administrator-only suspension/reactivation of regular accounts; JSON `{"isActive":false}` or `{"isActive":true}` |
| GET `/monitoring` | Admin/watchdog counters, active alerts, recent latency and cache metrics |
| POST `/analyze` | Multipart photo analysis; compatible direct save or private review |
| POST `/analysis-drafts/{id}/save` | Confirm reviewed ingredients and save; owner-only |
| DELETE `/analysis-drafts/{id}` | Discard a private review |
| GET `/meals` | Paginated authorized history; `page`, `perPage`, `sort`, `mealType`, `status`, `search`, `start`, `end`, `ownerId` (admin) |
| GET `/meals/summary` | Current user's aggregate totals; optional `start`, `end` are timezone-aware ISO times (exclusive end) |
| POST `/meals` | Existing JSON meal-create endpoint; server obtains nutrition |
| GET/PUT/DELETE `/meals/{id}` | Retrieve, replace or delete an authorized meal |
| GET `/meals/{id}/image` | Authenticated photo; verifies ownership and upload path |

## Administration

The dedicated admin routes use the current database role, not a role supplied by the browser. Responses are non-cacheable. User records expose only ID, name, email, role, active status, creation date and saved-meal count. Account passwords, hashes and signing secrets are not returned. Admins can use the existing `/meals` API to manage saved meals across accounts; ordinary users remain restricted to their own meals. Suspension is reversible and preserves saved data; a suspended account cannot log in or use an existing JWT. Administrator accounts cannot be modified through the status route. The watchdog credential is restricted to `/monitoring`, not administration. No public admin registration or role-promotion route exists. See `ADMIN_PANEL.md` for setup and acceptance checks.

## Photo and review

`POST /analyze` multipart fields: `image` (JPEG/PNG, max 5 MB), optional `title`, `mealType`, `notes`, `totalWeight` (grams), `plateDiameter` (5–100 cm), `portionSize` (`small`, `medium`, `large`), `knownIngredients` (max 250 characters), `allowAiEstimates` (legacy review API only; default false), and `review` (default false).

The website uses direct analysis (`review=false`) and automatically uses validated, labelled AI estimates only when a suitable USDA match is unavailable. A successful response is HTTP 201 with an automatically saved meal; ingredient editing is optional afterward. The legacy optional API review mode remains available to API clients. With `review=true`, A 200 response contains `draftId`, `title`, `mealType`, `ingredients`, `missing`, and `expiresIn`. Each ingredient includes name, estimated grams, AI confidence and optional preparation/portion uncertainty, a `nutrition` record if confidently matched, `candidates` for plausible review matches, and optionally an `aiEstimate` if the user requested it. A successful draft is not a completed analysis or saved meal. No complete nutrition total is shown when a source is missing. Drafts are private, bounded, short-lived (15 minutes), and reset on server restart.

Submit only names, grams, confidence, and explicit source choices to the save endpoint:

```json
{"ingredients":[{"name":"cooked white rice","grams":150,"confidence":0.9},{"name":"burrata","grams":80,"confidence":0.7,"selectedFdcId":12345}]}
```

`12345` is an example placeholder, not a verified food record: only an ID actually offered in that draft for that ingredient is accepted. For a shown AI estimate use `useAiEstimate:true` instead of `selectedFdcId`. The backend does not trust nutrient values supplied by clients. Edited/new food names receive a fresh lookup. Source approval and weight correction are performed before PostgreSQL storage. Successful save returns 201 with the meal and `Location`. Direct `review=false` returns 201 only when all sources resolve. AI fallback is automatic; the legacy flag cannot disable it.

## Nutrition provenance and calculations

New USDA ingredient snapshots include `source:"usda"`, actual `fdcId`, `matchedDescription`, `dataType`, heuristic `matchScore`, and `per100g` with kcal/protein/carbs/fat. AI estimates are marked `source:"ai-estimate"` and include their own `per100g` snapshot. Old records without provenance remain readable and are labelled accordingly in the UI. Gram-only edits reuse the stored per-100-g snapshot rather than requerying or scaling rounded old results. New identities must be looked up again. Nutrients are calculated server-side and rounded to one decimal per ingredient, with totals summed consistently. Protein/carbs/fat are grams; energy is kcal. No partial totals are presented as complete during an API outage.

## Failure handling

- 400: invalid request/ingredients or unavailable match during an edit; 401: missing/invalid/expired JWT; 403: forbidden; 404: missing/not-owned meal or expired/non-owned draft; 409: duplicate meal or concurrent draft save; 413/415: size/type/content validation.
- 422 `NUTRITION_NOT_FOUND`: direct analysis cannot resolve every ingredient from suitable USDA data or validated AI estimates.
- 429: authentication rate limit; provider rate limits are returned as controlled upstream errors.
- 502: AI/USDA unavailable or unusable response; 503: database unavailable or USDA rate limited; 504: shared analysis deadline exceeded.

Credentials and upstream raw error bodies must never be logged. Use the exact error code, model, timing and status for debugging. Users cannot promote themselves; an admin is created using the local backend CLI. Live deployment is loopback-only by default; HTTPS and stronger distributed session/rate-limit controls are needed before exposing it publicly.

## Rubric monitoring fields

`GET /api/v1/monitoring` remains admin/watchdog authorized. The response includes `data.metrics` (system/business/AI entries, each with `category`, `metric`, `value`, `threshold`, `reason`) and `data.alerts` (each has `rule`, `level`, `message`, `metric`, `value`, `threshold`). The watchdog delivers these alerts to a separate, localhost-only operations inbox service. `POST /notify` on that service requires the private watchdog bearer token and returns HTTP 201 after persisting the receipt. `GET http://localhost:8081/` displays received messages, not active-rule state. See `MONITORING_RUNBOOK.md` for configuration and demonstration.
