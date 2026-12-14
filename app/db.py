"""PostgreSQL meal history (FR-08): timestamp, image path, ingredient estimates and nutrition totals.

Uses asyncpg (non-blocking access, as chosen in the proposal). Selected at start-up when the
DATABASE_URL environment variable is set; otherwise the in-memory store in app/store.py is used.
Every database failure is counted by the monitor and surfaces as StoreUnavailable (HTTP 503).
"""

import asyncio
import json
import logging
from datetime import datetime, timezone

from app.exceptions import StoreUnavailable
from app.monitoring import monitor
from app.nutrition import analyze_ingredients
from app.store import _SEED

logger = logging.getLogger("food_analyzer.db")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meals (
    id          BIGSERIAL PRIMARY KEY,
    owner_id    TEXT        NOT NULL,
    title       TEXT        NOT NULL,
    meal_type   TEXT        NOT NULL CHECK (meal_type IN ('breakfast', 'lunch', 'dinner', 'snack')),
    eaten_at    TIMESTAMPTZ NOT NULL,
    image_path  TEXT        NOT NULL,
    notes       TEXT,
    status      TEXT        NOT NULL CHECK (status IN ('analyzed', 'unknown')),
    ingredients JSONB       NOT NULL DEFAULT '[]'::jsonb,
    totals      JSONB       NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_meals_owner_eaten ON meals (owner_id, eaten_at DESC);
"""


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _meal_number(meal_id: str) -> int | None:
    """'meal_106' -> 106 (None if the id has another shape)."""
    prefix = "meal_"
    if not meal_id.startswith(prefix):
        return None
    digits = meal_id[len(prefix):]
    return int(digits) if digits.isdigit() and len(digits) <= 18 else None


def _json(value):
    return json.loads(value) if isinstance(value, str) else value


def row_to_meal(row) -> dict:
    """Database row -> the meal dictionary used by the API (same keys as the in-memory store)."""
    return {
        "id": f"meal_{row['id']}",
        "ownerId": row["owner_id"],
        "title": row["title"],
        "mealType": row["meal_type"],
        "eatenAt": _iso(row["eaten_at"]),
        "imagePath": row["image_path"],
        "notes": row["notes"],
        "status": row["status"],
        "ingredients": _json(row["ingredients"]),
        "totals": _json(row["totals"]),
        "createdAt": _iso(row["created_at"]),
        "updatedAt": _iso(row["updated_at"]),
    }


class PostgresMealStore:
    kind = "postgresql"

    def __init__(self, pool):
        self.pool = pool

    async def _run(self, operation):
        try:
            async with self.pool.acquire() as conn:
                return await operation(conn)
        except Exception as exc:  # any driver, network or SQL problem
            monitor.record_db_error()
            logger.error("Database operation failed: %s", type(exc).__name__)
            raise StoreUnavailable("The meal history database is not available.") from exc

    async def ping(self) -> bool:
        try:
            async with self.pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            return True
        except Exception as exc:
            monitor.record_db_error()
            logger.error("Database connection check failed: %s", type(exc).__name__)
            return False

    async def close(self) -> None:
        await self.pool.close()

    async def all(self) -> list[dict]:
        rows = await self._run(lambda c: c.fetch("SELECT * FROM meals ORDER BY id"))
        return [row_to_meal(r) for r in rows]

    async def get(self, meal_id: str) -> dict | None:
        number = _meal_number(meal_id)
        if number is None:
            return None
        row = await self._run(lambda c: c.fetchrow("SELECT * FROM meals WHERE id = $1", number))
        return row_to_meal(row) if row else None

    async def find_duplicate(self, owner_id: str, title: str, eaten_at: str, exclude_id: str | None = None):
        exclude = _meal_number(exclude_id) if exclude_id else None
        row = await self._run(lambda c: c.fetchrow(
            "SELECT * FROM meals WHERE owner_id = $1 AND lower(title) = lower($2) AND eaten_at = $3 "
            "AND ($4::bigint IS NULL OR id <> $4) LIMIT 1",
            owner_id, title, _parse_iso(eaten_at), exclude,
        ))
        return row_to_meal(row) if row else None

    async def create(self, owner_id: str, fields: dict, facts: dict | None = None) -> dict:
        ingredients, totals, status = analyze_ingredients(fields["ingredients"], facts)
        row = await self._run(lambda c: c.fetchrow(
            "INSERT INTO meals (owner_id, title, meal_type, eaten_at, image_path, notes, status, ingredients, totals) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING *",
            owner_id, fields["title"], fields["mealType"], _parse_iso(fields["eatenAt"]),
            fields["imagePath"], fields.get("notes"), status, ingredients, totals,
        ))
        return row_to_meal(row)

    async def replace(self, meal_id: str, fields: dict, facts: dict | None = None) -> dict:
        number = _meal_number(meal_id)
        ingredients, totals, status = analyze_ingredients(fields["ingredients"], facts)
        row = await self._run(lambda c: c.fetchrow(
            "UPDATE meals SET title = $2, meal_type = $3, eaten_at = $4, image_path = $5, notes = $6, "
            "status = $7, ingredients = $8, totals = $9, updated_at = now() WHERE id = $1 RETURNING *",
            number, fields["title"], fields["mealType"], _parse_iso(fields["eatenAt"]),
            fields["imagePath"], fields.get("notes"), status, ingredients, totals,
        ))
        if row is None:
            raise KeyError(meal_id)
        return row_to_meal(row)

    async def delete(self, meal_id: str) -> None:
        number = _meal_number(meal_id)
        await self._run(lambda c: c.execute("DELETE FROM meals WHERE id = $1", number))

    async def count(self) -> int:
        return await self._run(lambda c: c.fetchval("SELECT count(*) FROM meals"))


async def create_pool(database_url: str, attempts: int = 15, delay: float = 2.0):
    """Open the connection pool, waiting for PostgreSQL to come up (useful with Docker Compose)."""
    import asyncpg

    async def init(conn):
        await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")

    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            return await asyncpg.create_pool(database_url, min_size=1, max_size=5, command_timeout=10, init=init)
        except (OSError, asyncpg.PostgresError) as exc:
            last_error = exc
            logger.warning("PostgreSQL is not ready (attempt %s/%s): %s", attempt, attempts, type(exc).__name__)
            await asyncio.sleep(delay)
    raise RuntimeError("Could not connect to PostgreSQL. Check DATABASE_URL and that the database is running.") from last_error


async def init_schema(pool) -> None:
    await pool.execute(SCHEMA_SQL)


async def seed_demo_data(pool) -> None:
    """Insert the five demo meals (meal_101 ... meal_105) when the table is empty."""
    if await pool.fetchval("SELECT count(*) FROM meals"):
        return
    seeded_at = _parse_iso("2026-11-18T18:00:00Z")
    async with pool.acquire() as conn:
        async with conn.transaction():
            for raw in _SEED:
                ingredients, totals, status = analyze_ingredients(raw["ingredients"])
                await conn.execute(
                    "INSERT INTO meals (id, owner_id, title, meal_type, eaten_at, image_path, notes, status, "
                    "ingredients, totals, created_at, updated_at) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $11)",
                    int(raw["id"].split("_")[1]), raw["ownerId"], raw["title"], raw["mealType"],
                    _parse_iso(raw["eatenAt"]), raw["imagePath"], raw.get("notes"), status,
                    ingredients, totals, seeded_at,
                )
            await conn.execute("SELECT setval(pg_get_serial_sequence('meals', 'id'), 105)")
    logger.info("Seeded %s demo meals.", len(_SEED))
