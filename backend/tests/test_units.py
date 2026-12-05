import base64
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.services.attachment_handler import AttachmentHandler
from app.services.ai_classifier import AIClassifier
from app.services.whatsapp_sender import WhatsAppSender


def test_msal_token_expiry_does_not_overflow_seconds():
    """Regressão: expires_in=3599 quebrava datetime.replace(second=...)."""
    from app.services.email_reader import MSALAuthenticator

    with patch("msal.ConfidentialClientApplication") as app_cls:
        app_cls.return_value.acquire_token_for_client.return_value = {
            "access_token": "tok", "expires_in": 3599,
        }
        auth = MSALAuthenticator()
        assert auth.get_token() == "tok"
        assert (auth._token_expiry - datetime.now(timezone.utc)).total_seconds() > 3500
        # segunda chamada usa cache
        auth.get_token()
        assert app_cls.return_value.acquire_token_for_client.call_count == 1


@pytest.mark.asyncio
async def test_attachments_saved_by_date_and_sender_without_overwrite(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {
        "received_at": datetime(2026, 5, 26, 11, 0, tzinfo=timezone.utc),
        "sender_email": "contas@fornecedor.com",
        "sender_name": "Fornecedor X",
    }
    data = base64.b64encode(b"%PDF-1.4 teste").decode()
    atts = [
        {"name": "nota.pdf", "contentType": "application/pdf", "contentBytes": data},
        {"name": "nota.pdf", "contentType": "application/pdf", "contentBytes": data},
        {"name": "virus.exe", "contentType": "application/octet-stream", "contentBytes": data},
    ]
    saved = await handler.save_attachments(email, atts)
    assert len(saved) == 2  # .exe bloqueado
    folder = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 2 and "nota.pdf" in names


def test_whatsapp_message_format_uses_local_time():
    sender = WhatsAppSender()
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação."},
    )
    assert msg.startswith("[CRITICO]\nNovo e-mail importante recebido")
    assert "Remetente: financeiro@empresa.com" in msg
    assert "08:42" in msg  # 11:42 UTC = 08:42 em São Paulo
    assert "Anexos: 2 arquivo(s)" in msg


def test_fallback_classifier_keywords():
    c = AIClassifier()
    assert c._fallback_classification(
        {"subject": "URGENTE: produção parada", "body_preview": ""})["priority"] == "CRITICO"
    assert c._fallback_classification(
        {"subject": "Contrato para assinatura", "body_preview": ""})["priority"] == "ALTO"
    assert c._fallback_classification(
        {"subject": "Newsletter semanal", "body_preview": "unsubscribe"})["is_spam"] is True
