import pytest
from fastapi.testclient import TestClient

from app.exceptions import AiProviderError
from app.main import app
from app.monitoring import monitor
from app.services import services
from app.settings import Settings
from app.store import store

A = {"Authorization": "Bearer user-a-token"}
B = {"Authorization": "Bearer user-b-token"}
ADMIN = {"Authorization": "Bearer admin-token"}

# Smallest useful fake photos: only the first bytes matter (the API checks the file signature).
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200


class FakeAi:
    """Stands in for the vision model. `answer` may be a string/dict or an exception to raise."""

    name = "fake"

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    async def analyze_image(self, image, mime):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


CHICKEN_RICE = {
    "title": "Chicken rice bowl",
    "mealType": "lunch",
    "ingredients": [
        {"name": "chicken breast", "grams": 150, "confidence": 0.94},
        {"name": "white rice", "grams": 200, "confidence": 0.9},
    ],
}


@pytest.fixture
def make_client(tmp_path):
    """Build a test client with hermetic settings (mock providers, in-memory store, temp upload dir)."""
    clients = []

    def build(**overrides):
        store.reset()
        monitor.reset()
        settings = Settings(upload_dir=str(tmp_path / "uploads"), **overrides)
        services.configure(settings)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield build
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def new_meal():
    return {
        "title": "Chicken salad",
        "mealType": "lunch",
        "eatenAt": "2026-11-18T13:05:00Z",
        "imagePath": "uploads/user-a/chicken-salad.jpg",
        "ingredients": [
            {"name": "chicken breast", "grams": 120, "confidence": 0.93},
            {"name": "lettuce", "grams": 60, "confidence": 0.81},
        ],
    }


__all__ = ["A", "B", "ADMIN", "JPEG", "PNG", "FakeAi", "CHICKEN_RICE", "AiProviderError"]
