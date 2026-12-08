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


@pytest.fixture
def exports(tmp_path):
    from app.fixtures.synthetic import build_exports

    return build_exports(tmp_path / "exports", 2026)
