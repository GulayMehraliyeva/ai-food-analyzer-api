# Accuracy and performance evaluation

No exact calorie count can be inferred from a single photograph. AI recognition, portion estimation, food preparation, hidden ingredients and USDA matching are separate error sources. This repository does not claim a measured nutritional accuracy percentage before a controlled experiment.

## Reference data

1. Prepare 10–20 photos: single foods (rice, chicken, broccoli, banana), simple mixed meals and complex meals. Include a non-food image in a separate unknown-meal test.
2. Weigh each edible ingredient **after preparation** with a kitchen scale. Record oil and sauce quantities separately when they are known. Save each photo as JPEG or PNG under a local `photos/` directory.
3. On FoodData Central (https://fdc.nal.usda.gov/), choose an appropriate reference record for each ingredient and preparation. Record its real FDC ID and values per 100 g. Do not use a dry-food record for cooked weight.
4. Copy `evaluation/reference_meals.csv` and fill one row per ingredient per photograph. `aliases` is a semicolon-separated list of equivalent names you have reviewed; don't add mismatched preparation states or foods as aliases. All rows for one photo share the same filename. The provided file contains headers only, not fabricated observations.

## Run

With the actual Docker application running and Python's `httpx` installed on the host:

```powershell
python -m pip install httpx
python scripts/benchmark_live.py evaluation/reference_meals.csv --photos photos --output benchmark-unassisted.json
python scripts/benchmark_live.py evaluation/reference_meals.csv --photos photos --use-total-weight --output benchmark-assisted.json
```

The script asks for an existing account's credentials (password hidden); it uses the private draft API, never saves test meals, and discards each draft. It disables AI nutrition estimates so an incomplete USDA result does not count as a successful full estimate. It records wall-clock response time, status/error, ingredient precision/recall using the explicit aliases, weight error for matching ingredients, exact reference FDC ID agreement, calorie/macronutrient error and successful full analyses within 15 seconds. Exact FDC agreement is conservative: equivalent valid records can have different IDs. Inspect the underlying USDA records manually for substantive match correctness. The report excludes failed/incomplete requests from numeric nutrition error metrics but includes them in success rates and latency; report both to avoid selection bias. Percentage error is undefined for zero reference values. Non-food tests are performed separately because they have no reference ingredients.

## Compare and interpret

- Formula: absolute percentage error = abs(estimate - reference) / reference × 100; use absolute error for zero reference values.
- Reference nutrient amount = measured grams × reference per-100-g amount / 100.
- Compare automatic and measured-total-weight-assisted runs using the same photographs. For a further controlled test, manually correct each ingredient to its actual measured weight and select its correct FDC record, then compare the calculated totals.
- Suggested project goals (not proven benchmarks): ingredient precision ≥85%, appropriate USDA match rate ≥90%, deterministic calculation exact within rounding tolerance, mean calorie APE ≤20% for simple meals, ≥95% success under normal service conditions, all automated tests passing. Report the actual result, including any missed target.
- Performance: repeat on a cold cache and a warm cache, record median, mean and P95 response time plus successful full responses ≤15 s. The backend enforces a 120-second default processing deadline (the performance target is still 15 seconds) but network, upload and third-party outages make a guaranteed success in 15 seconds impossible. Document misses instead of silently raising the timeout or reporting failed requests as successes.

## Quick rubric evaluation: actual one-click response time

If reference weights are not yet ready, the rubric accepts measured response time or error rate on a test set. Use a fixed set of 10–20 non-sensitive real meal images, plus optionally a separately reported non-food case. Put them in `photos/`, record which model and timeout settings you used, and use a dedicated test account (this mode intentionally saves real meals and verifies they can be retrieved). Run:

```powershell
python -m pip install httpx
python scripts/benchmark_one_click.py --photos photos --output benchmark-one-click.json
```

Direct analysis always uses USDA first and automatically uses valid, clearly labelled AI estimates for unmatched ingredients. The script records actual elapsed POST response time including the save, then verifies the saved record separately; retrieval verification is outside the timed POST. It includes failed/unknown inputs in denominators, reports successful full saved meals within 15 s, mean/median/P95 and source coverage. Report the actual configuration, including cache state and source coverage. This measures operational performance, **not recognition accuracy or nutrient accuracy**. Use the reference experiment above for accuracy. Do not report a success percentage or latency before running the script. Use a separate test account and delete benchmark records through the UI if no longer needed. Keep photos and reports with any sensitive content private.
