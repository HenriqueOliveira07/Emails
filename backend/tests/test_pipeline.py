"""Teste ponta a ponta do ciclo de processamento com SQLite e serviços simulados."""
from unittest.mock import patch

import pytest

RAW = [
    {"id": "m1", "subject": "Aprovação urgente de pagamento",
     "from": {"emailAddress": {"address": "financeiro@empresa.com", "name": "Financeiro"}},
     "toRecipients": [], "body": {"content": "x"}, "bodyPreview": "Pagar hoje",
     "receivedDateTime": "2026-05-26T11:42:00Z", "hasAttachments": False},
    {"id": "m2", "subject": "boom",
     "from": {"emailAddress": {"address": "a@b.com", "name": ""}},
     "toRecipients": [], "body": {"content": "x"}, "bodyPreview": "",
     "receivedDateTime": "2026-05-26T11:43:00Z", "hasAttachments": False},
    {"id": "m3", "subject": "Newsletter",
     "from": {"emailAddress": {"address": "news@x.com", "name": ""}},
     "toRecipients": [], "body": {"content": "x"}, "bodyPreview": "",
     "receivedDateTime": "2026-05-26T11:44:00Z", "hasAttachments": False},
]


from app.services.email_reader import OutlookEmailReader as _RealReader


class FakeReader:
    marked = []
    parse_email = _RealReader.parse_email

    async def get_new_emails(self, max_emails=25):
        return RAW

    async def mark_as_read(self, mid):
        FakeReader.marked.append(mid)

    async def get_attachments(self, mid):
        return []

    async def close(self):
        pass


class FakeClassifier:
    def classify_email(self, parsed):
        if parsed["subject"] == "boom":
            raise RuntimeError("falha simulada")
        if parsed["subject"] == "Newsletter":
            return {"priority": "BAIXO", "is_spam": True}
        return {"priority": "CRITICO", "summary": "Aprovar", "category": "Pagamento",
                "keywords_found": ["pagamento"], "is_spam": False, "action_required": True}


class FakeWhatsApp:
    sent = []

    def format_message(self, e, a):
        return "msg"

    async def send_email_notification(self, e, a):
        FakeWhatsApp.sent.append(e["message_id"])
        return {"success": True, "external_id": "wa1"}

    async def close(self):
        pass


@pytest.mark.asyncio
async def test_cycle_isolates_failures_and_marks_read_after_commit():
    from app.db.database import create_tables, AsyncSessionLocal
    from app.models.email import EmailRecord
    from app.workers.tasks import _check_new_emails_async
    from sqlalchemy import select

    await create_tables()
    with patch("app.services.email_reader.OutlookEmailReader", FakeReader), \
         patch("app.services.ai_classifier.AIClassifier", FakeClassifier), \
         patch("app.services.whatsapp_sender.WhatsAppSender", FakeWhatsApp):
        stats = await _check_new_emails_async()

    assert stats["emails_processed"] == 1
    assert stats["emails_ignored"] == 1
    assert stats["errors"] == 1
    assert stats["notifications_sent"] == 1
    # e-mail com falha NÃO é marcado como lido -> será reprocessado
    assert FakeReader.marked == ["m1", "m3"]
    assert FakeWhatsApp.sent == ["m1"]
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(EmailRecord))).scalars().all()
        assert [r.message_id for r in rows] == ["m1"]
        assert rows[0].whatsapp_sent is True
