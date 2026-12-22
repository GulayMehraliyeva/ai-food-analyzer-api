# Demo use cases — AI Food Analyzer

These are six implemented flows. Demonstrate them in the live product; these are not claims that the final live deployment has already been verified. All saved meal data are persistent in Docker live mode. The automated test profile is offline only.

| ID | Actor and goal | Main steps | Error / alternative path | Result |
|---|---|---|---|---|
| UC-01 | Visitor: create and access a private account | Register with name/email/password; sign in; open personal dashboard. | Duplicate email or invalid password is rejected; wrong login returns an error. | Account is stored in PostgreSQL; server returns an expiring JWT for authorized access. |
| UC-02 | Signed-in user: estimate nutrition from a meal photo | Choose a JPEG/PNG; click Analyze; Gemma identifies ingredients/grams; USDA lookup and deterministic calculation; view result. | Invalid image is rejected; unidentified meal is saved as unknown without usable nutrition; unavailable provider or missing nutrition yields a safe error, or automatically labelled AI estimate if appropriate. | An identified meal and source-labelled nutrition are saved automatically. |
| UC-03 | Signed-in user: retrieve and correct a saved meal | Open History; find the meal; edit grams or ingredients; save; open Dashboard. | Invalid weight is rejected; changed food needs a fresh lookup; another user's meal is inaccessible. | Stored ingredient data and recalculated totals are shown; updated dashboard uses saved data. |
| UC-04 | Signed-in user: manage meal history | Open History; use filters; open a record; delete an unwanted test meal and confirm the UI action. | Cancel deletion to keep the meal; nonexistent or unauthorized record is rejected. | Meal disappears from stored history and dashboard totals update. |
| UC-05 | Administrator: monitor real activity and receive an alert | Sign in as admin; inspect system/business/AI values and thresholds; after a successful meal analysis reaches configured volume threshold, watchdog forwards the rule to the operations inbox; open inbox and inspect receipt. | Normal users receive 403 at monitoring; if inbox delivery fails, the watchdog retries while rule is active; restore normal threshold after demo. | A real saved-meal event triggers a notification carrying metric, value, threshold and receiver timestamp. |

| UC-06 | Administrator: manage registered accounts | Sign in as admin; open Admin panel → Users; search an account; inspect meal count; suspend a disposable regular account; verify its login/access is denied; reactivate it. | Regular users and watchdog credentials cannot use admin routes; administrator accounts are protected. | Account access is restored on reactivation, and meal history is preserved. |

## Demo evidence

- UC-01: live login and server-validated negative case (e.g., wrong password).
- UC-02: fresh upload and result; show at least one actual source description/FDC ID where available.
- UC-03: edit grams and show recalculated totals plus saved record.
- UC-04: use a separate disposable meal for deletion so the primary analyzed record remains available.
- UC-05: show Admin panel → Monitoring and separately received notification with current timestamp (not a historical screenshot).
- UC-06: optionally demonstrate reversible suspension/reactivation of a disposable account; do not use a teammate’s main account.

For a ten-minute demo, prepare normal/admin sessions in separate browser profiles or private windows and an extra disposable meal ahead of time. Do not imply prepared data is a newly created record.
