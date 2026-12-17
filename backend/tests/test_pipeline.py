"""Teste de ponta a ponta do ciclo de processamento com integrações simuladas."""
import asyncio
import base64

import pytest

from app.services.whatsapp_sender import WhatsAppSender as RealWhatsAppSender
from app.workers import tasks


RAW = [
    {
        "id": "msg-critico",
        "subject": "Aprovação urgente de pagamento",
        "from": {"emailAddress": {"address": "financeiro@empresa.com", "name": "Fornecedor X"}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "body": {"content": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.", "contentType": "text"},
        "bodyPreview": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
        "receivedDateTime": "2026-05-26T08:42:00Z",
        "hasAttachments": True,
    },
    {
        "id": "msg-spam",
        "subject": "Newsletter semanal",
        "from": {"emailAddress": {"address": "news@marketing.com", "name": "News"}},
        "toRecipients": [],
        "body": {"content": "unsubscribe", "contentType": "text"},
        "bodyPreview": "unsubscribe",
        "receivedDateTime": "2026-05-26T08:00:00Z",
        "hasAttachments": False,
    },
]


class FakeReader:
    marked = []

    async def get_new_emails(self, max_emails=25):
        return RAW

    async def get_attachments(self, message_id):
        data = base64.b64encode(b"%PDF-1.4 teste").decode()
        return [
            {"name": "boleto.pdf", "contentType": "application/pdf", "contentBytes": data},
            {"name": "boleto.pdf", "contentType": "application/pdf", "contentBytes": data},
        ]

    async def mark_as_read(self, message_id):
        FakeReader.marked.append(message_id)

    async def close(self):
        pass


class FakeClassifier:
    def classify_email(self, email):
        if "Newsletter" in email["subject"]:
            return {"is_spam": True, "priority": "BAIXO"}
        return {
            "priority": "CRITICO",
            "category": "Pagamento",
            "summary": "Fornecedor aguardando aprovação do pagamento até hoje às 12h.",
            "keywords_found": ["urgente", "pagamento"],
            "action_required": True,
            "is_spam": False,
        }


class FakeWhatsApp:
    sent = []

    async def send_email_notification(self, email, ai):
        FakeWhatsApp.sent.append(self.format_message(email, ai))
        return {"success": True, "external_id": "wamid.1"}

    def format_message(self, email, ai):
        return RealWhatsAppSender.format_message(self, email, ai)

    async def close(self):
        pass


@pytest.fixture
def patched(monkeypatch, tmp_path):
    from app.services import email_reader, ai_classifier, whatsapp_sender, attachment_handler
    from app.config import settings

    FakeReader.parse_email = email_reader.OutlookEmailReader.parse_email
    FakeReader.marked = []
    FakeWhatsApp.sent = []
    monkeypatch.setattr(email_reader, "OutlookEmailReader", FakeReader)
    monkeypatch.setattr(ai_classifier, "AIClassifier", FakeClassifier)
    monkeypatch.setattr(whatsapp_sender, "WhatsAppSender", FakeWhatsApp)
    monkeypatch.setattr(settings, "ATTACHMENTS_BASE_PATH", str(tmp_path))
    return tmp_path


def test_cycle_processes_notifies_and_saves(patched):
    from app.db.database import create_tables, drop_tables

    async def run():
        await drop_tables()
        await create_tables()
        first = await tasks._check_new_emails_async()
        second = await tasks._check_new_emails_async()
        return first, second

    first, second = asyncio.run(run())

    assert first["emails_processed"] == 1
    assert first["emails_ignored"] == 1
    assert first["notifications_sent"] == 1
    assert first["attachments_saved"] == 2
    assert first["errors"] == 0
    # Segunda execução não reprocessa nem renotifica
    assert second["emails_processed"] == 0
    assert second["notifications_sent"] == 0

    msg = FakeWhatsApp.sent[0]
    assert "CRÍTICO" in msg and "financeiro@empresa.com" in msg and "Anexos" in msg

    files = sorted(p.name for p in patched.rglob("*.pdf"))
    assert len(files) == 2 and len(set(files)) == 2
    folder = next(patched.rglob("*.pdf")).parent
    assert folder.relative_to(patched).parts[:3] == ("2026", "05", "26")
    assert "msg-critico" in FakeReader.marked
    assert msg.startswith("[CRÍTICO]\nNovo e-mail importante recebido")
    assert "Horário: 26/05/2026 05:42" in msg  # America/Sao_Paulo


def test_failure_rolls_back_and_keeps_email_unread(patched, monkeypatch):
    from app.db.database import create_tables, drop_tables

    async def boom(self, email, ai):
        raise RuntimeError("whatsapp fora do ar")

    monkeypatch.setattr(FakeWhatsApp, "send_email_notification", boom)

    async def run():
        await drop_tables()
        await create_tables()
        return await tasks._check_new_emails_async()

    stats = asyncio.run(run())
    assert stats["errors"] == 1
    assert stats["emails_processed"] == 0
    assert stats["attachments_saved"] == 0
    # Não marcado como lido -> será reprocessado no próximo ciclo
    assert "msg-critico" not in FakeReader.marked
    assert "msg-spam" in FakeReader.marked

    async def count():
        from sqlalchemy import func, select
        from app.db.database import AsyncSessionLocal
        from app.models.email import EmailRecord
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(func.count()).select_from(EmailRecord))).scalar()

    assert asyncio.run(count()) == 0
