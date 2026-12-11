import asyncio
import base64
from datetime import datetime, timezone

from app.services.attachment_handler import AttachmentHandler
from app.services.whatsapp_sender import WhatsAppSender


def test_formato_mensagem_whatsapp():
    sender = WhatsAppSender()
    msg = sender.format_message(
        {
            "sender_email": "financeiro@empresa.com",
            "subject": "Aprovação urgente de pagamento",
            "received_at": datetime(2026, 5, 26, 11, 42, tzinfo=timezone.utc),
            "has_attachments": True,
            "attachment_count": 2,
        },
        {"priority": "CRITICO", "summary": "Fornecedor aguardando aprovação até 12h."},
    )
    asyncio.run(sender.close())
    assert msg.startswith("[CRÍTICO]\nNovo e-mail importante recebido")
    assert "Remetente: financeiro@empresa.com" in msg
    assert "26/05/2026 08:42" in msg  # convertido para America/Sao_Paulo
    assert "Anexos: 2 arquivo(s)" in msg


def test_anexos_organizados_e_sem_duplicidade(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    email = {
        "sender_email": "x@fornecedor.com",
        "sender_name": "Fornecedor X",
        "received_at": datetime(2026, 5, 26, 10, 0, tzinfo=timezone.utc),
    }
    att = {"name": "nota.pdf", "contentType": "application/pdf",
           "contentBytes": base64.b64encode(b"%PDF-1.4 teste").decode()}
    first = asyncio.run(handler.save_attachments(email, [att]))
    second = asyncio.run(handler.save_attachments(email, [att]))
    folder = tmp_path / "2026" / "05" / "26" / "Fornecedor X"
    assert folder.is_dir()
    names = sorted(p.name for p in folder.iterdir())
    assert len(names) == 2 and first[0]["filename"] != second[0]["filename"]


def test_extensao_perigosa_bloqueada(tmp_path):
    handler = AttachmentHandler(base_path=str(tmp_path))
    att = {"name": "fatura.exe", "contentBytes": base64.b64encode(b"MZ").decode()}
    saved = asyncio.run(handler.save_attachments({"sender_email": "a@b.com"}, [att]))
    assert saved == []
