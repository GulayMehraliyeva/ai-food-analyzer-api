# Hosted Gemma + Admin Panel — verification record

## Tests executed on this package

- Backend: `python -m pytest -q --cov=app --cov-report=term` — **187 passed**, **89% statement coverage** (2,317 statements, 262 missed; Python 3.13.5, offline fixtures/mocked external HTTP). This includes a hosted Gemma request test and a mixed USDA/AI estimate upload, calculation, automatic save and read-back integration test using the test store. Includes 14 additional administration tests covering access control, search/pagination, safe account fields, suspension/reactivation, and database error handling. Administration tests use a controlled database double, not a live PostgreSQL server.
- Setup helper: fresh configuration and existing-configuration upgrade smoke checks passed. Verified generation of private secrets, duplicate normalization, removal of obsolete provider settings, and retention of the existing database password and API key.
- Frontend: all 16 JS/JSX source files parsed/transpiled without syntax errors using TypeScript; five mocked-fetch admin API smoke checks passed with Node.js. Full Vitest and Vite build were not run here because npm dependencies were not present in the offline package cache. The frontend Dockerfile runs both on a real build.
- Docker Compose, actual PostgreSQL, Google and USDA calls, browser rendering and live alert delivery were not exercised in this environment. Run the documented commands locally. The test suite's offline coverage does not establish accuracy or live readiness.

## Prior live observations (before this cleanup)

The team supplied website screenshots showing successful analysis of a chicken/coleslaw/cucumber plate and a chicken grain bowl. The latter showed five USDA-backed ingredients and two ingredients with AI estimate badges (farro and yogurt sauce). These are examples of the prior working deployment, not a new live test of this package. Exact serving weights were not measured, and these examples do not establish accuracy or latency. Confirm the actual model from backend logs and run a fixed test set before reporting numerical results.

## Before submitting

1. Rebuild the Docker stack using the preserved private `.env` and original volumes.
2. Confirm registration/login, real photo analysis, both source types, History, editing, and responsive layout. Check the actual model and elapsed time in backend logs.
3. Run the full Docker backend suite and frontend tests/build.
4. Run the one-click benchmark on a fixed set of real images and report the measured results, including failures and the 15-second target.
5. Create or sign in as a real administrator, verify Overview and Users, check reversible suspension of a disposable account, and verify cross-account meal filtering. Check the automatic schema upgrade on existing data.
6. Trigger and receive a new real alert in the operations inbox. Rehearse the 10-minute demo and verify AI-use disclosure.

No evaluation results were invented. The reference CSV is a template. The 120-second processing deadline does not establish achievement of the 15-second target.
