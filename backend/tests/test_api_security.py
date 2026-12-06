"""Testes do controle de acesso por X-API-Key."""
import asyncio

import pytest
from fastapi import HTTPException

from app.api import security
from app.config import settings


def run(coro):
    return asyncio.run(coro)


def test_rejects_missing_key(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    with pytest.raises(HTTPException) as exc:
        run(security.require_api_key(None))
    assert exc.value.status_code == 401


def test_rejects_wrong_key(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    with pytest.raises(HTTPException):
        run(security.require_api_key("errada"))


def test_accepts_correct_key(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    assert run(security.require_api_key("segredo")) is None


def test_fail_closed_in_production_without_key(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    with pytest.raises(HTTPException) as exc:
        run(security.require_api_key(None))
    assert exc.value.status_code == 503


def test_routes_protected_and_health_public(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app

    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    client = TestClient(app)  # sem "with": não executa o lifespan (sem banco)
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/dashboard/stats").status_code == 401
    assert client.post("/api/notifications/manual", json={"email_id": 1, "message": "x"}).status_code == 401
