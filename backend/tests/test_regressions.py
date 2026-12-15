"""Testes de regressão: token MSAL, controle de acesso e classificação fallback."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.config import settings


def _request(headers=None):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "path": "/api/x", "client": ("1.2.3.4", 0)})


def test_msal_token_expiry_handles_long_lifetimes():
    from app.services.email_reader import MSALAuthenticator

    with patch("msal.ConfidentialClientApplication") as app_cls:
        app_cls.return_value.acquire_token_for_client.return_value = {
            "access_token": "tok", "expires_in": 3599,
        }
        auth = MSALAuthenticator()
        assert auth.get_token() == "tok"  # antes: ValueError (second must be in 0..59)
        remaining = (auth._token_expiry - datetime.now(timezone.utc)).total_seconds()
        assert 3500 < remaining <= 3599
        auth.get_token()
        assert app_cls.return_value.acquire_token_for_client.call_count == 1  # cache


def test_api_key_required_when_configured(monkeypatch):
    from app.api.security import require_api_key

    monkeypatch.setattr(settings, "API_KEY", "segredo")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(require_api_key(_request()))
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException):
        asyncio.run(require_api_key(_request({"X-API-Key": "errado"})))
    asyncio.run(require_api_key(_request({"X-API-Key": "segredo"})))


def test_api_key_disabled_when_empty(monkeypatch):
    from app.api.security import require_api_key

    monkeypatch.setattr(settings, "API_KEY", "")
    asyncio.run(require_api_key(_request()))


def test_fallback_classification_priorities():
    from app.services.ai_classifier import AIClassifier

    c = AIClassifier.__new__(AIClassifier)
    crit = c._fallback_classification({"subject": "URGENTE: sistema parado", "body_preview": ""})
    assert crit["priority"] == "CRITICO" and not crit["is_spam"]
    low = c._fallback_classification({"subject": "Olá", "body_preview": "tudo bem?"})
    assert low["priority"] == "BAIXO"
