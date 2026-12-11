from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


def test_token_obrigatorio_quando_configurado(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_TOKEN", "segredo-teste")
    with TestClient(app) as c:
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/dashboard/stats").status_code == 401
        assert c.get("/api/dashboard/stats", headers={"Authorization": "Bearer errado"}).status_code == 401
        assert c.get("/api/dashboard/stats", headers={"Authorization": "Bearer segredo-teste"}).status_code == 200
        assert c.get("/api/emails", headers={"X-API-Key": "segredo-teste"}).status_code == 200


def test_producao_sem_token_bloqueia(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_TOKEN", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with TestClient(app) as c:
        assert c.get("/api/dashboard/stats").status_code == 503
