import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("WRAPPED_DATA_DIR", str(tmp_path))
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>wrapped</html>")
    monkeypatch.setenv("WRAPPED_STATIC_DIR", str(static))
    for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OLLAMA_API_BASE"):
        monkeypatch.delenv(key, raising=False)

    from app import config, db

    config.get_config.cache_clear()
    db.reset_engine()
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c
    db.reset_engine()
    config.get_config.cache_clear()


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["conversations"] == 0


def test_settings_defaults_and_update(client):
    s = client.get("/api/settings").json()
    assert s["year_window"] == "calendar"
    assert set(s["sensitivity"].values()) == {False}
    assert len(s["sensitivity"]) == 11

    r = client.patch(
        "/api/settings", json={"year_window": "last_12_months", "sensitivity": {"identity": True}}
    )
    assert r.status_code == 200
    s = r.json()
    assert s["year_window"] == "last_12_months"
    assert s["sensitivity"]["identity"] is True
    assert s["sensitivity"]["mental_health"] is False


def test_settings_rejects_bad_values(client):
    assert client.patch("/api/settings", json={"year_window": "forever"}).status_code == 422
    assert client.patch("/api/settings", json={"sensitivity": {"nope": True}}).status_code == 422


def test_providers_without_keys(client):
    p = client.get("/api/providers").json()
    assert p["anthropic"]["configured"] is False
    assert p["openai"]["configured"] is False


def test_spa_fallback(client):
    assert "wrapped" in client.get("/").text
    assert "wrapped" in client.get("/shelf/2026").text
    assert client.get("/api/nope").status_code == 404
