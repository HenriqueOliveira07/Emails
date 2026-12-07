"""Testes unitários das regras centrais (sem dependências externas)."""
import asyncio
import base64
from datetime import datetime, timezone

from app.services.ai_classifier import AIClassifier
from app.services.attachment_handler import AttachmentHandler
from app.services.whatsapp_sender import WhatsAppSender

EMAIL = {
    "subject": "Aprovação urgente de pagamento",
    "sender_email": "financeiro@empresa.com",
    "sender_name": "Fornecedor X",
    "body_preview": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
    "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
    "has_attachments": True,
    "attachment_count": 2,
}


def _att(name: str, data: bytes) -> dict:
    return {"name": name, "contentBytes": base64.b64encode(data).decode()}


def test_whatsapp_format_uses_accent_and_local_time():
    msg = WhatsAppSender().format_message(EMAIL, {"priority": "CRITICO", "summary": "Resumo"})
    assert msg.startswith("[CRÍTICO]\nNovo e-mail importante recebido")
    assert "Horário: 26/05/2026 08:42" in msg  # 11:42 UTC = 08:42 em São Paulo
    assert "Anexos: 2 arquivo(s)" in msg


def test_fallback_classification_without_api_key():
    result = AIClassifier().classify_email(EMAIL)
    assert result["priority"] in ("CRITICO", "ALTO")
    assert result["is_spam"] is False


def test_attachments_organized_deduplicated_and_filtered(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    atts = [
        _att("nota.pdf", b"%PDF-1.4 teste"),
        _att("nota.pdf", b"%PDF-1.4 outra"),
        _att("planilha.xlsx", b"PK\x03\x04"),
        _att("virus.pdf.exe", b"MZ\x90"),
        _att("disfarcado.pdf", b"MZ\x90\x00"),
        _att("script.ps1", b"Write-Host"),
        _att("desconhecido.xyz", b"abc"),
    ]
    saved = asyncio.run(handler.save_attachments(EMAIL, atts))
    names = sorted(s["filename"] for s in saved)
    assert len(saved) == 3
    assert "nota.pdf" in names and "planilha.xlsx" in names
    folder = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert sorted(p.name for p in folder.iterdir()) == names
