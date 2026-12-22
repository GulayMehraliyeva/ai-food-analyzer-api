# AI Food Analyzer

Photo-based meal analysis and nutrition tracking. The application identifies visible ingredients, estimates edible portion weights, obtains nutrition from USDA FoodData Central wherever a suitable record exists, and uses explicitly labelled AI estimates for unmatched ingredients when valid estimates are available. It automatically calculates and saves the meal. Photo-derived values are approximate, not medical measurements.

## Using the meal tracker

Set a daily goal on Dashboard. This preference is saved per account in the current browser. From a saved meal, open Details to inspect its photo and Nutrition sources. For eligible meals, switch between Weight and Calories, then select an ingredient or Advanced stats. After saving an ingredient edit, Compare changes displays the last recalculation in the current view.

## Architecture

```text
Browser (React, http://localhost:8080)
  -> FastAPI (http://localhost:8000)
       -> Google Gemini API -> configured image model
       -> USDA FoodData Central -> compatible per-100-g nutrition
       -> PostgreSQL -> accounts, meal history, source snapshots and cache
  <- saved meal, totals and ingredient source labels
Watchdog -> health/monitoring -> independent notification inbox (http://localhost:8081)
```

The backend calls Google's hosted API. The model is selected by `GEMINI_MODEL`. A fresh setup reads the template in `.env.example`. Existing private configuration may differ. Compose defaults to `gemma-4-26b-a4b-it` if the model variable is empty or unset. Check the running backend's configuration and verify access using a real image. Listing a fallback does not guarantee it is available for your key.

## Features

- Registration and login, Argon2 password hashing, JWT authentication and server-enforced user/admin roles.
- JPEG/PNG upload up to 5 MB, image validation and preprocessing, AI output schema validation.
- One-click recognition, edible weight estimates, USDA-first nutrition, automatic labelled AI fallback, and immediate saving. Optional measured total weight and meal facts can improve estimates.
- Individual USDA FDC links, approximate-match labels, AI estimate badges, and meal-level nutrition warning. Confidence is model-reported, not calibrated accuracy.
- Personal dashboard, searchable history, ingredient editing, recalculation and deletion. Weight-only edits reuse stored nutrition snapshots.
- Dedicated admin panel: persistent account and meal overview, searchable account management, reversible suspension/reactivation, all-user meal management, system monitoring and a link to the separate alert inbox.
- PostgreSQL constraints and persistence, 24-hour nutrition cache, operational metrics and a separate alert inbox.

## Quick start on macOS

From the repository root, with Docker Desktop running, use the following commands for a fresh installation. Keep your existing private configuration when upgrading.

```sh
test -f .env || python3 setup_env.py
open -e .env
```

Set the Google and USDA keys privately. Verify the primary and optional fallback model names against your account. Save the file, then run the following commands.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
open http://localhost:8080
```

Create an account through the website. To add an administrator with a different email address, run `docker compose exec backend python -m scripts.create_admin`. Never commit private configuration. For local tests run `docker compose exec frontend nginx -t` to check nginx and use the offline test commands below for application code.

## Setup from scratch (Windows / PowerShell)

Requirements: Docker Desktop running in Linux-container mode, Docker Compose v2, Python 3 (for the setup helper and optional benchmarks), a Google AI Studio API key and a USDA FoodData Central API key.

1. Extract the project and open its root folder in VS Code (the folder containing `docker-compose.yml`).
2. Generate private configuration:

   ```powershell
   python setup_env.py --final-defaults
   ```

3. Open `.env` and fill in `GEMINI_API_KEY` and `USDA_API_KEY`. Get the keys at https://aistudio.google.com/apikey and https://fdc.nal.usda.gov/api-key-signup.html. Keep the generated secrets private. The relevant settings are:

   ```dotenv
   AI_PROVIDER=gemini
   GEMINI_MODEL=gemini-3.1-flash-lite
   GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite
   AI_TIMEOUT_SECONDS=60
   USDA_TIMEOUT_SECONDS=4
   ANALYSIS_TIMEOUT_SECONDS=120
   ```

   These are maximum waiting times, not performance promises. The original 15-second performance target and monitoring threshold are unchanged. Never include `.env` or actual credentials in Git.

4. Build and start:

   ```powershell
   docker compose config --quiet
   docker compose up -d --build
   docker compose ps
   ```

5. Open http://localhost:8080 and register or log in. Choose a meal photo and click **Analyze meal**. A successful identified meal is saved automatically. Open History to verify persistence. The API documentation is at http://localhost:8000/docs.
6. To create an administrator (only necessary if you do not already have an admin account):

   ```powershell
   docker compose exec backend python -m scripts.create_admin
   ```

   Open the website in another browser profile and sign in using that admin email/password. The Admin panel opens on sign-in. Its Overview, Business analytics, Users, Meals and Monitoring sections are available only to administrators; the separate received-alert inbox is at http://localhost:8081. See [Admin panel guide](docs/ADMIN_PANEL.md).

### Upgrade an existing installation without losing data

Keep the same Compose project name, volumes and private settings for upgrades. Back up the existing database and configuration first. Use `docker compose ls -a` to confirm the project. Rebuild only the frontend for these UI changes with `docker compose up -d --build --no-deps frontend` on an existing compatible backend. A separate project name creates separate default volumes. Two stacks cannot share the same published ports.

On startup, the accounts schema adds an `is_active` column if missing, with `TRUE` as the default for existing accounts. No data reset is necessary.

The matching cache uses a new table version to avoid reusing incompatible old matches. Historical meals and their nutrition snapshots remain intact; old records are not retroactively recalculated.

## Analysis workflow

1. Authenticate the user and validate the uploaded photo. Optimize the image and strip metadata before external inference.
2. Send the photo to the configured hosted model with instructions to identify visible foods, realistic edible weights, confidence, portion uncertainty and possible per-100-g fallback estimates.
3. Parse and validate the structured JSON. No food recognized yields an unknown record with no calculated nutrition. Invalid responses and upstream failures produce controlled errors.
4. For each ingredient, search USDA, rank compatible records and optionally use bounded model-assisted candidate selection or search expansion. The model cannot invent a USDA FDC ID. Reject incompatible preparation/food forms; prefer an appropriate generic record rather than a different specific food.
5. For unmatched ingredients, automatically use the initial AI estimate if it passes nutritional validation. Do not silently substitute AI for a USDA service outage. If neither source is usable, fail safely rather than present incomplete totals as complete.
6. Calculate each nutrient as `grams / 100 × nutrient per 100 g`, sum rounded ingredient values, store the result with its source, and return the saved meal to the UI.

The normal website has no review checkbox or second save step. The optional private draft API is retained only for API compatibility and the controlled USDA-only reference benchmark; it is not exposed in the website.

## Testing

Offline backend regression suite (no Google/USDA network calls, no live database needed):

```powershell
python -m pip install -r requirements.txt
python -m pytest --cov=app --cov-report=term
```

Or with Docker (the `.env` must be configured sufficiently for Compose interpolation):

```powershell
docker compose run --rm --no-deps -e FOOD_LIVE_MODE=false -e DATABASE_URL= -e AI_PROVIDER=mock -e NUTRITION_PROVIDER=mock backend python -m pytest --cov=app --cov-report=term
```

Frontend tests and build (Node.js 22):

```powershell
cd frontend
npm install
npm run test
npm run build
cd ..
```

The frontend Dockerfile also runs these tests before building. Automated tests use controlled fixtures and mocked provider responses. They are not proof of live accuracy, live PostgreSQL connectivity, provider availability or performance. See [verification notes](docs/FINAL_VALIDATION.md).

## Monitoring and evaluation

The system monitors HTTP errors, database failures, AI failures, latency, USDA errors/quota and successful saved-meal volume. The watchdog sends real threshold notifications to the independent inbox. See [monitoring runbook](docs/MONITORING_RUNBOOK.md) for threshold reasons, response steps and a live alert demonstration. Before the demo, a temporary `SAVED_MEAL_ALERT_THRESHOLD=1` can trigger a real notification from a new saved meal; explain the change and restore 30 afterward.

Run the actual one-click benchmark with a fixed set of non-sensitive meal images and a dedicated account:

```powershell
python -m pip install httpx
python scripts/benchmark_one_click.py --photos photos --output benchmark-one-click.json
```

This records latency, errors, verified saved meals and source coverage. For reference-weight accuracy testing, see [accuracy evaluation](docs/ACCURACY_EVALUATION.md). The supplied CSV is intentionally a template, not fabricated ground truth. Report actual measured results, including failures and requests exceeding 15 seconds.

## Project structure

| Location | Responsibility |
| --- | --- |
| `app/ai/` | Google API transport, recognition schema and semantic matching |
| `app/nutrition_service.py`, `app/nutrition.py` | USDA lookup, matching/cache, nutrition calculations |
| `app/routers/` | Authentication, analysis, meals and monitoring endpoints |
| `app/db.py`, `app/accounts.py`, `app/auth.py` | Database, accounts, JWT and authorization |
| `frontend/` | React website, nginx, frontend tests |
| `scripts/` | Watchdog, notification receiver, admin setup and benchmarks |
| `tests/` | Offline regression suite |
| `evaluation/` | Reference data template |
| `postman/` | Live API request collection |
| `docs/` | API, use cases, evaluation, administration and disclosure |

## Troubleshooting

- `JWT_SECRET` / `WATCHDOG_TOKEN` startup error: run the setup helper; each must be at least 32 characters. Do not share their values.
- PostgreSQL password authentication failed: check `docker compose logs db --tail=30`. Restore the existing database password in `.env` or synchronize a new password inside PostgreSQL and `.env`. Do not delete volumes.
- AI unavailable: inspect `docker compose logs backend --tail=100` for the actual requested model, HTTP status or timeout. Confirm the API key and model access. Check `docker compose exec backend printenv AI_PROVIDER GEMINI_MODEL AI_TIMEOUT_SECONDS ANALYSIS_TIMEOUT_SECONDS` (never print secrets). After configuration changes recreate the backend; after code changes rebuild it.
- USDA unavailable: confirm key/quota and inspect logs. Do not treat outage failures as normal unmatched ingredients.
- Port conflict: stop the other Compose stack using ports 8080/8000/8081; retain its volumes.

## Submission documentation

[Use cases](docs/USE_CASES.md) · [API](docs/API.md) · [Monitoring](docs/MONITORING_RUNBOOK.md) · [Evaluation](docs/ACCURACY_EVALUATION.md) · [Administrator panel](docs/ADMIN_PANEL.md) · [AI-use disclosure](docs/AI_USE_DISCLOSURE.md)

Known limitations: photo-only weight estimation is approximate; similar food varieties and preparation may be hard to distinguish; AI nutrition estimates are unverified; compatible USDA records can still differ from the actual recipe. API availability and quota affect latency. The hosted model is pretrained, not trained by the team. The system is intended for local academic demonstration, not public production deployment or medical advice.
