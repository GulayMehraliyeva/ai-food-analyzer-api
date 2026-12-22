# Administrator panel

The administrator panel is part of the existing React website, not a sixth service. Sign in to http://localhost:8080 with a database-backed administrator account. Normal accounts do not see the Admin panel tab; the FastAPI backend separately enforces administrator access.

## First administrator

If no admin exists yet, start the existing Docker stack and run in its project folder:

```powershell
docker compose exec backend python -m scripts.create_admin
```

Enter a new email address that is not already registered, a display name and a private password of at least 12 characters; enter it again to confirm. There is no built-in live admin password. A previously created administrator can keep using their existing account. Public registration always creates a regular user.

## Business analytics

Open Admin panel → Business analytics, choose 7, 14 or 30 days and select a bar to inspect that day. Refresh after saving a new meal. Periods use the saved meal date in browser local time, including today. Admin meals count. Failed requests and deleted records are absent.

- Nutrition coverage divides analyzed meals by saved meals. It cannot measure AI accuracy or upload success.
- Repeat use counts accounts with analyzed meals on at least two distinct dates divided by accounts with any analyzed meal in the period.
- USDA only requires all ingredients to be USDA-backed. Includes AI estimates requires at least one AI nutrition estimate. Both use analyzed meals as the denominator. Incomplete records can leave these shares below 100% combined.
- This view aggregates up to 500 records in the browser. Choose a shorter period if prompted. Monitoring remains separate and reflects operational counters.

## Sections

- **Overview:** persistent counts of registered, active and suspended accounts, administrators, saved/analyzed/unknown meals, and meals containing at least one AI-estimated ingredient. Refresh reads the database again. These are not the rolling counters in Monitoring.
- **Users:** case-insensitive name/email search, status filter, pagination, account creation dates and meal counts. View meals opens the Meals section filtered to that account. Suspend or Reactivate requires confirmation and updates the account's stored status without deleting meals. Administrator accounts are protected; the UI cannot change roles, delete accounts or read password hashes.
- **Meals:** the existing protected meal history and editor, accessible across accounts for admins. Inspect source labels and photos, filter by title/ingredient/type/status/date, edit quantities or delete a record after confirmation. The top-level personal History tab remains restricted to the admin's own meals, as is the personal Dashboard. Only use test accounts/meal records for a classroom demo.
- **Monitoring:** existing live system, business and AI counters, latency, nutrition cache, providers, thresholds and alerts. Refreshes every 10 seconds. Counters reset on backend restart, unlike persistent Overview totals.
- **Notification inbox:** link to the separate local operations inbox at http://localhost:8081, which shows received notifications. It is not a publicly authenticated admin endpoint; the default Docker binding restricts it to the local machine. Do not expose it publicly without authentication.

## Upgrade and security

The accounts table adds `is_active BOOLEAN NOT NULL DEFAULT TRUE` at startup through an idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`. Existing accounts default to active. The database and meal history are not reset. Retain the same Compose project and volumes; keep the existing private `.env`, especially the database password. Back up the database before upgrading any production-like installation.

The new endpoints are `GET /api/v1/admin/overview`, `GET /api/v1/admin/users`, and `PATCH /api/v1/admin/users/{id}/status`. They require a valid administrator JWT and the database's current role. They do not accept the watchdog credential. Queries use bound parameters and never return password hashes. While suspended, a regular account cannot log in or use a previously issued token on subsequent protected requests. On reactivation, a still-unexpired token can become valid again; this is reversible access suspension, not permanent session revocation. The application does not include a full audit trail or global session-revocation service. It is intended for a local university prototype.

## Local acceptance checks

1. Build/restart using `docker compose up -d --build`. Check `docker compose ps` and backend startup logs.
2. Sign in with a real admin. Open Overview and compare counts with known test records. Open Users, search and filter by status.
3. Create a disposable normal account in a separate browser profile. Save a meal, confirm it appears in the admin's Meals section, and verify a normal account cannot see another user's meal.
4. From Admin panel → Users, suspend the disposable account. A subsequent protected request and a new login should both return 401. Reactivate it and sign in again. Confirm its meal remains present. The admin's own account should have no suspension button.
5. Check Monitoring and open the independent notification inbox. Trigger and verify a fresh alert using the documented demo procedure.
6. Run the backend suite and frontend build. The offline tests cover authorization and account-state behavior using a database double; live PostgreSQL migration and browser rendering must be verified locally.
