from fastapi.testclient import TestClient


def test_api_requires_token(monkeypatch):
    from app.config import settings
    import app.main as main

    monkeypatch.setattr(main, "create_tables", lambda: _noop())
    monkeypatch.setattr(settings, "API_TOKEN", "segredo")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    client = TestClient(main.app)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/settings/keywords").status_code == 401
    assert client.get("/api/settings/keywords", headers={"Authorization": "Bearer errado"}).status_code == 401
    assert client.get("/api/settings/keywords", headers={"Authorization": "Bearer segredo"}).status_code == 200


async def _noop():
    return None
