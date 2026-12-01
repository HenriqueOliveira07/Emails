"""Testes unitários das partes críticas (sem dependências externas)."""
from datetime import datetime, timezone
from unittest.mock import patch

from app.services.email_reader import MSALAuthenticator, OutlookEmailReader
from app.services.ai_classifier import AIClassifier
from app.services.whatsapp_sender import WhatsAppSender
from app.services.attachment_handler import AttachmentHandler


def test_token_expiry_does_not_overflow_seconds():
    """Regressão: expires_in=3599 quebrava datetime.replace(second=...)."""
    with patch("msal.ConfidentialClientApplication") as app_cls:
        app_cls.return_value.acquire_token_for_client.return_value = {
            "access_token": "tok", "expires_in": 3599,
        }
        auth = MSALAuthenticator()
        assert auth.get_token() == "tok"
        delta = (auth._token_expiry - datetime.now(timezone.utc)).total_seconds()
        assert 3500 < delta <= 3600
        # Segundo acesso usa o cache
        auth.get_token()
        assert app_cls.return_value.acquire_token_for_client.call_count == 1


def test_parse_email_extracts_fields():
    with patch("msal.ConfidentialClientApplication"):
        reader = OutlookEmailReader()
    parsed = reader.parse_email({
        "id": "abc",
        "subject": "Aprovação urgente de pagamento",
        "from": {"emailAddress": {"address": "financeiro@empresa.com", "name": "Financeiro"}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "body": {"content": "<p>Oi</p>", "contentType": "html"},
        "bodyPreview": "Oi",
        "receivedDateTime": "2026-05-26T08:42:00Z",
        "hasAttachments": True,
    })
    assert parsed["message_id"] == "abc"
    assert parsed["sender_email"] == "financeiro@empresa.com"
    assert parsed["recipients"] == ["eu@empresa.com"]
    assert parsed["received_at"].hour == 8
    assert parsed["has_attachments"] is True


def test_fallback_classification_flags_critical_keywords():
    clf = AIClassifier.__new__(AIClassifier)
    result = clf._fallback_classification({
        "subject": "URGENTE: falha na produção",
        "body_preview": "parada total da linha",
    })
    assert result["priority"] in ("CRITICO", "ALTO")
    assert result["is_spam"] is False


def test_whatsapp_message_format():
    sender = WhatsAppSender.__new__(WhatsAppSender)
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 8, 42, tzinfo=timezone.utc),
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação."},
    )
    assert "financeiro@empresa.com" in msg
    assert "Aprovação urgente de pagamento" in msg
    assert "2" in msg


def test_attachment_unique_filename_and_path(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    (tmp_path / "nota.pdf").write_bytes(b"x")
    new_name = handler._unique_filename(tmp_path, "nota.pdf")
    assert new_name != "nota.pdf" and new_name.endswith(".pdf")
    ok, _ = handler._is_extension_allowed("malware.exe")
    assert not ok
    ok, _ = handler._is_extension_allowed("relatorio.xlsx")
    assert ok
