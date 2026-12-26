"""Contrato HTTP do envio por template e do reenvio de alertas."""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from app.config import settings
from app.models.email import PriorityLevel
from app.services.whatsapp_sender import WhatsAppSender

EMAIL = {
    "sender_email": "financeiro@empresa.com",
    "subject": "Aprovação\r\nurgente",
    "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
    "has_attachments": True,
    "attachment_count": 2,
}
AI = {"priority": "CRITICO", "summary": "Linha 1\n\n\tLinha 2     fim"}
EXPECTED = [
    "CRÍTICO", "financeiro@empresa.com", "Aprovação urgente",
    "26/05/2026 08:42", "Linha 1 Linha 2 fim", "2 arquivo(s)",
]


def _sender(provider, status=200, body=None):
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(status, json=body or {"sid": "SM1", "messages": [{"id": "wamid"}]})

    s = WhatsAppSender()
    s._provider = provider
    s._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return s, sent


def test_twilio_template(monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_CONTENT_SID", "HX1")
    s, sent = _sender("twilio")
    assert asyncio.run(s.send_email_notification(EMAIL, AI))["success"]
    form = parse_qs(sent[0])
    assert form["ContentSid"] == ["HX1"] and "Body" not in form
    assert json.loads(form["ContentVariables"][0]) == {str(i): v for i, v in enumerate(EXPECTED, 1)}


def test_meta_template(monkeypatch):
    monkeypatch.setattr(settings, "META_WHATSAPP_TEMPLATE_NAME", "alerta_email")
    s, sent = _sender("meta")
    assert asyncio.run(s.send_email_notification(EMAIL, AI))["success"]
    payload = json.loads(sent[0])
    assert payload["type"] == "template" and "text" not in payload
    params = payload["template"]["components"][0]["parameters"]
    assert [p["text"] for p in params] == EXPECTED


@pytest.mark.parametrize("provider", ["twilio", "meta"])
def test_free_text_without_template(monkeypatch, provider):
    monkeypatch.setattr(settings, "TWILIO_CONTENT_SID", "")
    monkeypatch.setattr(settings, "META_WHATSAPP_TEMPLATE_NAME", "")
    s, sent = _sender(provider)
    asyncio.run(s.send_email_notification(EMAIL, AI))
    text = parse_qs(sent[0])["Body"][0] if provider == "twilio" else json.loads(sent[0])["text"]["body"]
    assert text.startswith("[CRÍTICO]\nNovo e-mail importante recebido")


def test_variables_never_empty_and_fit_limit():
    s = WhatsAppSender()
    out = s.template_variables({"sender_name": "n" * 999, "subject": "s" * 999}, {"summary": "r" * 999})
    assert sum(map(len, out)) < 800
    assert all(s.template_variables({}, {}))


def test_resend_uses_template_only_for_email_alerts(monkeypatch):
    monkeypatch.setattr(settings, "TWILIO_CONTENT_SID", "HX1")
    s, sent = _sender("twilio")
    email = SimpleNamespace(
        sender_name="", sender_email=EMAIL["sender_email"], subject=EMAIL["subject"],
        received_at=EMAIL["received_at"], body_preview="", has_attachments=True, attachment_count=2,
        priority=PriorityLevel.CRITICAL, ai_summary=AI["summary"],
    )
    alert = SimpleNamespace(recipient="+55", message_body=s.format_message(EMAIL, AI))
    manual = SimpleNamespace(recipient="+55", message_body="Recado manual")

    async def both():
        await s.resend(alert, email)
        await s.resend(manual, email)
    asyncio.run(both())
    assert list(json.loads(parse_qs(sent[0])["ContentVariables"][0]).values()) == EXPECTED
    assert parse_qs(sent[1])["Body"] == ["Recado manual"]


def test_provider_rejection_reason_is_kept():
    s, _ = _sender("twilio", 400, {"code": 63016, "message": "outside the allowed window"})
    result = asyncio.run(s.send_email_notification(EMAIL, AI))
    assert not result["success"] and "63016" in result["error"]
