"""
API tests. These need FastAPI's TestClient, which needs fastapi + httpx
installed. If this environment doesn't have network access to install
them (as in the sandbox this project was authored in), these tests are
SKIPPED, not silently assumed to pass -- pytest will report them as
skipped with the reason below, and the testing report says so explicitly.
Install `fastapi`, `httpx` and `uvicorn` (all in requirements.txt) and
re-run to actually exercise this file.
"""
import pytest

fastapi = pytest.importorskip("fastapi", reason="fastapi not installed in this environment")
pytest.importorskip("httpx", reason="httpx (needed by fastapi TestClient) not installed")

from fastapi.testclient import TestClient  # noqa: E402

from jarvis.api import create_app  # noqa: E402
from jarvis.config import Settings  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    settings = Settings(data_dir=tmp_path)
    app = create_app(settings)
    return TestClient(app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_tools_listed(client):
    r = client.get("/tools")
    assert r.status_code == 200
    names = [t["name"] for t in r.json()]
    assert "file_manager" in names


def test_chat_system_info(client):
    r = client.post("/chat", json={"message": "check my ram"})
    assert r.status_code == 200
    body = r.json()
    assert body["outcomes"][0]["result"]["ok"]


def test_memory_roundtrip(client):
    r = client.post("/memory", json={"kind": "preference", "value": "likes dark mode", "key": "theme"})
    assert r.status_code == 200
    mem_id = r.json()["id"]
    r2 = client.get("/memory")
    assert any(m["id"] == mem_id for m in r2.json())
    r3 = client.delete(f"/memory/{mem_id}")
    assert r3.status_code == 200


def test_auth_required_when_key_set(tmp_path):
    settings = Settings(data_dir=tmp_path, api_key="secret123")
    app = create_app(settings)
    c = TestClient(app)
    r = c.get("/tools")
    assert r.status_code == 401
    r2 = c.get("/tools", headers={"X-API-Key": "secret123"})
    assert r2.status_code == 200
