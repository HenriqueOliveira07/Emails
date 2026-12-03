from datetime import datetime, timezone

from app.services.whatsapp_sender import WhatsAppSender


def test_message_matches_expected_layout():
    msg = WhatsAppSender().format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {
            "priority": "CRITICO",
            "summary": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
            "category": "Pagamento",
        },
    )
    lines = msg.splitlines()
    assert lines[0] == "[CRITICO]"
    assert "Remetente: financeiro@empresa.com" in msg
    assert "Assunto: Aprovação urgente de pagamento" in msg
    assert "26/05/2026 08:42" in msg  # convertido para America/Sao_Paulo
    assert "Anexos: 2 arquivo(s)" in msg
