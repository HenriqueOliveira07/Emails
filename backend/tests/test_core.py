"""Testes de regressão das partes puras do pipeline (sem rede/banco)."""
import base64
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.services.attachment_handler import AttachmentHandler
from app.services.email_reader import MSALAuthenticator, OutlookEmailReader
from app.services.whatsapp_sender import WhatsAppSender


def test_msal_token_expiry_handles_long_lifetimes():
    """expires_in=3599 quebrava com ValueError (second must be in 0..59)."""
    with patch("app.services.email_reader.msal.ConfidentialClientApplication") as app_cls:
        app_cls.return_value.acquire_token_for_client.return_value = {
            "access_token": "tok", "expires_in": 3599}
        auth = MSALAuthenticator()
        assert auth.get_token() == "tok"
    remaining = (auth._token_expiry - datetime.now(timezone.utc)).total_seconds()
    assert 3500 < remaining <= 3599
    # token em cache é reutilizado sem nova chamada
    with patch.object(auth._app, "acquire_token_for_client") as m:
        assert auth.get_token() == "tok"
        m.assert_not_called()


def test_parse_email_graph_payload():
    reader = OutlookEmailReader.__new__(OutlookEmailReader)
    parsed = reader.parse_email({
        "id": "abc",
        "subject": "Aprovação urgente de pagamento",
        "from": {"emailAddress": {"address": "financeiro@empresa.com", "name": "Financeiro"}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "receivedDateTime": "2026-12-20T08:42:00Z",
        "hasAttachments": True,
        "bodyPreview": "Fornecedor aguardando aprovação",
    })
    assert parsed["sender_email"] == "financeiro@empresa.com"
    assert parsed["recipients"] == ["eu@empresa.com"]
    assert parsed["received_at"] == datetime(2026, 12, 20, 8, 42, tzinfo=timezone.utc)


def test_whatsapp_message_format():
    sender = WhatsAppSender.__new__(WhatsAppSender)
    msg = sender.format_message(
        {"sender_email": "financeiro@empresa.com", "subject": "Aprovação urgente de pagamento",
         "received_at": datetime(2026, 12, 20, 8, 42, tzinfo=timezone.utc),
         "has_attachments": True, "attachment_count": 2},
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação até 12h."},
    )
    assert msg.startswith("[CRITICO]\nNovo e-mail importante recebido")
    assert "Remetente: financeiro@empresa.com" in msg
    assert "Anexos: 2 arquivo(s)" in msg


@pytest.mark.asyncio
async def test_attachments_saved_by_date_and_sender_without_overwrite(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {"sender_email": "x@fornecedor.com", "sender_name": "Fornecedor X",
             "received_at": datetime(2026, 5, 26, 10, 0, tzinfo=timezone.utc)}
    att = {"name": "nota.pdf", "contentBytes": base64.b64encode(b"%PDF-1.4 a").decode()}
    first = await handler.save_attachments(email, [att])
    second = await handler.save_attachments(email, [att])
    dest = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert len(list(dest.iterdir())) == 2
    assert first[0]["filename"] != second[0]["filename"]


@pytest.mark.asyncio
async def test_dangerous_attachment_rejected(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {"sender_email": "a@b.com", "received_at": datetime.now(timezone.utc)}
    att = {"name": "fatura.exe", "contentBytes": base64.b64encode(b"MZ").decode()}
    saved = await handler.save_attachments(email, [att])
    assert all(not s.get("filename", "").endswith(".exe") for s in saved)
