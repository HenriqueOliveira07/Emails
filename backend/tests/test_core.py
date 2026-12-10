"""Testes unitários das regras centrais: anexos, mensagem WhatsApp e classificação."""
import asyncio
import base64
from datetime import datetime, timezone

from app.services.attachment_handler import AttachmentHandler
from app.services.ai_classifier import AIClassifier
from app.services.whatsapp_sender import WhatsAppSender


def _att(name: str, data: bytes = b"conteudo") -> dict:
    return {"name": name, "contentType": "", "contentBytes": base64.b64encode(data).decode()}


EMAIL = {
    "sender_email": "financeiro@empresa.com",
    "sender_name": "Fornecedor X",
    "subject": "Aprovação urgente de pagamento",
    "body_preview": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
    "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
    "has_attachments": True,
    "attachment_count": 2,
}


def test_attachments_organized_by_date_and_sender(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    saved = asyncio.run(handler.save_attachments(EMAIL, [_att("nota.pdf", b"%PDF-1.4"), _att("dados.csv")]))
    assert len(saved) == 2
    for item in saved:
        assert item["file_path"].startswith(str(tmp_path / "2026" / "05" / "26" / "Fornecedor X"))


def test_duplicate_filenames_are_renamed(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    first = asyncio.run(handler.save_attachments(EMAIL, [_att("planilha.xlsx", b"a")]))
    second = asyncio.run(handler.save_attachments(EMAIL, [_att("planilha.xlsx", b"b")]))
    assert first[0]["filename"] == "planilha.xlsx"
    assert second[0]["filename"] != "planilha.xlsx"
    assert second[0]["filename"].endswith(".xlsx")


def test_dangerous_and_unknown_extensions_blocked(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    saved = asyncio.run(handler.save_attachments(
        EMAIL, [_att("fatura.pdf.exe"), _att("pagina.html"), _att("contrato.docx")]
    ))
    assert [s["filename"] for s in saved] == ["contrato.docx"]


def test_whatsapp_message_format_uses_local_time_and_accented_label():
    sender = WhatsAppSender()
    msg = sender.format_message(EMAIL, {
        "priority": "CRITICO",
        "summary": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
        "category": "Financeiro",
    })
    asyncio.run(sender.close())
    lines = msg.splitlines()
    assert lines[0] == "[CRÍTICO]"
    assert lines[1] == "Novo e-mail importante recebido"
    assert "Assunto: Aprovação urgente de pagamento" in msg
    # 11:42 UTC == 08:42 em America/Sao_Paulo
    assert "Horário: 26/05/2026 08:42" in msg
    assert "Anexos: 2 arquivo(s)" in msg


def test_fallback_classification_by_keywords():
    clf = AIClassifier()
    assert clf._fallback_classification({"subject": "URGENTE: parada na linha", "body_preview": ""})["priority"] == "CRITICO"
    low = clf._fallback_classification({"subject": "Olá", "body_preview": "tudo bem?"})
    assert low["priority"] == "BAIXO" and low["is_spam"] is False
