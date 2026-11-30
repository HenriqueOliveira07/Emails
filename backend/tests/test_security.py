import pytest
from fastapi import HTTPException

from app.api import security
from app.config import settings


@pytest.mark.asyncio
async def test_api_key_disabled_allows_access(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "")
    assert await security.require_api_key(None) is None


@pytest.mark.asyncio
async def test_api_key_missing_or_wrong_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    for value in (None, "", "errada"):
        with pytest.raises(HTTPException) as exc:
            await security.require_api_key(value)
        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_api_key_correct_is_accepted(monkeypatch):
    monkeypatch.setattr(settings, "API_ACCESS_KEY", "segredo")
    assert await security.require_api_key("segredo") is None


def test_routers_are_protected():
    from app.main import app

    protected = [
        r for r in app.routes
        if getattr(r, "path", "").startswith(("/api/dashboard", "/api/emails", "/api/notifications", "/api/settings"))
    ]
    assert protected
    for route in protected:
        deps = [d.call for d in route.dependant.dependencies]
        assert security.require_api_key in deps, route.path
