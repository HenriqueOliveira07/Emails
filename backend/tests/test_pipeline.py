"""Teste ponta a ponta do ciclo de monitoramento com Outlook e WhatsApp simulados."""
import asyncio
import base64
from unittest.mock import AsyncMock, patch

from sqlalchemy import func, select

from app.db.database import AsyncSessionLocal, create_tables
from app.models.email import EmailAttachment, EmailRecord
from app.models.notification import NotificationLog
from app.workers import tasks


def _raw(mid, subject, sender="financeiro@empresa.com", attachments=False, body="Favor aprovar hoje."):
    return {
        "id": mid, "subject": subject, "bodyPreview": body,
        "body": {"content": body, "contentType": "text"},
        "from": {"emailAddress": {"address": sender, "name": "Financeiro"}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "receivedDateTime": "2026-05-26T11:42:00Z",
        "hasAttachments": attachments, "importance": "normal",
    }


MAILBOX = [
    _raw("m1", "URGENTE: aprovação de pagamento", attachments=True),
    _raw("m2", "Newsletter de dezembro", sender="news@marketing.com", body="unsubscribe"),
    _raw("m3", "Almoço sexta?", sender="colega@empresa.com", body="Bora?"),
]


async def _count(model, *where):
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count(model.id)).where(*where))).scalar()


def test_ciclo_completo_e_idempotente():
    asyncio.run(create_tables())
    pdf = {"name": "boleto.pdf", "contentType": "application/pdf",
           "contentBytes": base64.b64encode(b"%PDF-1.4").decode()}

    with patch("app.services.email_reader.OutlookEmailReader.get_new_emails",
               new=AsyncMock(return_value=MAILBOX)), \
         patch("app.services.email_reader.OutlookEmailReader.get_attachments",
               new=AsyncMock(return_value=[pdf])), \
         patch("app.services.email_reader.OutlookEmailReader.mark_as_read", new=AsyncMock()) as mark, \
         patch("app.services.whatsapp_sender.WhatsAppSender._send_message",
               new=AsyncMock(return_value={"success": True, "external_id": "wamid.1"})) as send:
        stats = asyncio.run(tasks._check_new_emails_async())
        assert stats["emails_processed"] == 2
        assert stats["emails_ignored"] == 1
        assert stats["attachments_saved"] == 1
        assert stats["notifications_sent"] == 1
        assert stats["errors"] == 0
        assert send.await_count == 1
        assert "[CRÍTICO]" in send.await_args.args[1]
        mark.assert_not_awaited()  # MARK_AS_READ=False preserva o "não lido"

        # Segundo ciclo com os mesmos e-mails: nada é reprocessado nem reenviado
        stats2 = asyncio.run(tasks._check_new_emails_async())
        assert stats2["emails_processed"] == 0 and stats2["emails_ignored"] == 0
        assert send.await_count == 1

    assert asyncio.run(_count(EmailRecord)) == 3
    assert asyncio.run(_count(EmailRecord, EmailRecord.is_spam.is_(True))) == 1
    assert asyncio.run(_count(EmailAttachment)) == 1
    assert asyncio.run(_count(NotificationLog)) == 1
