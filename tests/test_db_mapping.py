from datetime import datetime, timezone

from app.db import SCHEMA_SQL, _iso, _meal_number, _parse_iso, row_to_meal


def test_meal_number_parsing():
    assert _meal_number("meal_106") == 106
    assert _meal_number("meal_abc") is None
    assert _meal_number("task_1") is None
    assert _meal_number("meal_" + "9" * 30) is None


def test_timestamp_round_trip_uses_utc_z():
    assert _iso(_parse_iso("2026-11-18T13:05:00Z")) == "2026-11-18T13:05:00Z"
    assert _iso(_parse_iso("2026-11-18T17:05:00+04:00")) == "2026-11-18T13:05:00Z"


def test_row_to_meal_matches_the_api_shape():
    stamp = datetime(2026, 11, 18, 13, 5, tzinfo=timezone.utc)
    row = {
        "id": 106, "owner_id": "user-a", "title": "Lunch", "meal_type": "lunch", "eaten_at": stamp,
        "image_path": "uploads/user-a/x.jpg", "notes": None, "status": "analyzed",
        "ingredients": '[{"name": "egg"}]', "totals": {"calories": 1.0}, "created_at": stamp, "updated_at": stamp,
    }
    meal = row_to_meal(row)
    assert meal["id"] == "meal_106" and meal["ingredients"] == [{"name": "egg"}]
    assert list(meal) == [
        "id", "ownerId", "title", "mealType", "eatenAt", "imagePath", "notes",
        "status", "ingredients", "totals", "createdAt", "updatedAt",
    ]


def test_schema_defines_the_history_columns():
    for column in ("eaten_at", "image_path", "ingredients JSONB", "totals", "meal_type"):
        assert column in SCHEMA_SQL
