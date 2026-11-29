from datetime import datetime, timezone

from app.services.whatsapp_sender import WhatsAppSender


def test_format_matches_expected_layout():
    sender = WhatsAppSender()
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação do pagamento até hoje às 12h."},
    )
    lines = msg.splitlines()
    assert lines[0] == "[CRÍTICO]"
    assert "Remetente: financeiro@empresa.com" in lines
    assert "Horário: 26/05/2026 08:42" in lines  # convertido para America/Sao_Paulo
    assert "Fornecedor aguardando aprovação do pagamento até hoje às 12h." in lines
    assert lines[-1] == "Anexos: 2 arquivo(s)"
