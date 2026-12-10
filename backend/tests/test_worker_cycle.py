"""
Teste de integração do ciclo de processamento (Celery task) contra PostgreSQL real.

Executado apenas quando TEST_DATABASE_URL está definido, por exemplo:
    TEST_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:5433/emails_test \
    DATABASE_URL=$TEST_DATABASE_URL pytest tests/test_worker_cycle.py
Os serviços externos (Graph API, Claude, WhatsApp) são substituídos por fakes.
"""
import os
from datetime import datetime, timezone

import pytest

from app.services.email_reader import OutlookEmailReader

_REAL_PARSE = OutlookEmailReader.parse_email

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL não definido"
)


def _raw(msg_id: str, subject: str) -> dict:
    return {
        "id": msg_id,
        "subject": subject,
        "from": {"emailAddress": {"address": "financeiro@empresa.com", "name": "Financeiro"}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "body": {"content": subject, "contentType": "text"},
        "bodyPreview": subject,
        "receivedDateTime": datetime.now(timezone.utc).isoformat(),
        "hasAttachments": False,
    }


class FakeReader:
    inbox: list = []
    marked_read: list = []

    def __init__(self):
        pass

    async def get_new_emails(self, max_emails=25):
        return list(FakeReader.inbox)

    def parse_email(self, raw):
        return _REAL_PARSE(self, raw)

    async def get_attachments(self, message_id):
        return []

    async def mark_as_read(self, message_id):
        FakeReader.marked_read.append(message_id)

    async def close(self):
        pass


class FakeClassifier:
    def classify_email(self, data):
        if "EXPLODIR" in data["subject"]:
            raise RuntimeError("falha simulada na IA")
        return {"priority": "CRITICO", "summary": "resumo", "category": "Financeiro",
                "keywords_found": ["urgente"], "is_spam": False, "action_required": True}


class FakeWhatsApp:
    sent: list = []

    async def send_email_notification(self, parsed, ai):
        FakeWhatsApp.sent.append(parsed["message_id"])
        return {"success": True, "external_id": "wa-1"}

    def format_message(self, parsed, ai):
        return "msg"

    async def close(self):
        pass


def test_cycle_isolates_failures_and_survives_multiple_runs(monkeypatch, tmp_path):
    import asyncio
    from app.db.database import create_tables, drop_tables, engine
    from app.services import email_reader, ai_classifier, whatsapp_sender, attachment_handler
    from app.workers import tasks
    import app.models  # noqa: F401  (registra todas as tabelas no metadata)

    async def reset():
        await drop_tables()
        await create_tables()
        await engine.dispose()
    asyncio.run(reset())

    monkeypatch.setattr(email_reader, "OutlookEmailReader", FakeReader)
    monkeypatch.setattr(ai_classifier, "AIClassifier", FakeClassifier)
    monkeypatch.setattr(whatsapp_sender, "WhatsAppSender", FakeWhatsApp)
    monkeypatch.setattr(attachment_handler.settings, "ATTACHMENTS_BASE_PATH", str(tmp_path))

    FakeReader.inbox = [_raw("m1", "Pagamento urgente"), _raw("m2", "EXPLODIR"), _raw("m3", "Contrato urgente")]
    FakeReader.marked_read, FakeWhatsApp.sent = [], []

    # Primeira execução: m2 falha, m1 e m3 devem ser persistidos.
    stats = tasks.run_async(tasks._check_new_emails_async())
    assert stats["emails_processed"] == 2
    assert stats["errors"] == 1
    assert FakeReader.marked_read == ["m1", "m3"]  # e-mail com falha continua não lido
    assert FakeWhatsApp.sent == ["m1", "m3"]

    # Segunda execução no mesmo processo (novo event loop): não pode falhar
    # por conexões presas ao loop anterior, e não deve duplicar registros.
    stats2 = tasks.run_async(tasks._check_new_emails_async())
    assert stats2["emails_processed"] == 0
    assert stats2["errors"] == 1

    async def count():
        from sqlalchemy import func, select
        from app.db.database import AsyncSessionLocal
        from app.models.email import EmailRecord
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(func.count(EmailRecord.id)))).scalar()
    assert tasks.run_async(count()) == 2
