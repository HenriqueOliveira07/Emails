from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.config import settings
from app.core.security import require_api_key

app = FastAPI()


@app.get("/protegido", dependencies=[Depends(require_api_key)])
def protegido():
    return {"ok": True}


client = TestClient(app)


def test_rejects_missing_or_wrong_key(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "segredo")
    assert client.get("/protegido").status_code == 401
    assert client.get("/protegido", headers={"X-API-Key": "errada"}).status_code == 401


def test_accepts_correct_key(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "segredo")
    assert client.get("/protegido", headers={"X-API-Key": "segredo"}).status_code == 200


def test_disabled_when_key_empty(monkeypatch):
    monkeypatch.setattr(settings, "API_KEY", "")
    assert client.get("/protegido").status_code == 200
