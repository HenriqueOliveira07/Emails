"""
Ciclo completo do worker contra um PostgreSQL real, com Outlook, Claude e WhatsApp simulados.
Execute com: TEST_DATABASE_URL=postgresql+asyncpg://... pytest tests/test_pipeline_integration.py
"""
import asyncio
import base64
import os

import pytest

DB_URL = os.environ.get("TEST_DATABASE_URL")
from app.services.email_reader import OutlookEmailReader as _RealReader  # noqa: E402
from app.services.whatsapp_sender import WhatsAppSender as _RealWhatsApp  # noqa: E402

pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL não definido")


def _msg(mid, sender, subject, body, has_att=False, headers=None):
    return {
        "id": mid,
        "subject": subject,
        "from": {"emailAddress": {"address": sender, "name": ""}},
        "toRecipients": [{"emailAddress": {"address": "eu@empresa.com"}}],
        "bodyPreview": body,
        "body": {"content": body, "contentType": "text"},
        "receivedDateTime": "2026-05-26T11:42:00Z",
        "hasAttachments": has_att,
        "importance": "normal",
        "internetMessageHeaders": [{"name": k, "value": v} for k, v in (headers or {}).items()],
    }


INBOX = [
    _msg("m1", "financeiro@empresa.com", "Aprovação urgente de pagamento",
         "Fornecedor aguardando aprovação até 12h.", has_att=True),
    _msg("m2", "news@loja.com", "Ofertas da semana", "Promoções",
         headers={"List-Unsubscribe": "<mailto:x@loja.com>"}),
    _msg("m3", "promo@marketing.exemplo.com", "Oi", "..."),
    _msg("m4", "colega@empresa.com", "Relatório semanal", "Segue relatório."),
]


class FakeReader:
    marked = []
    since = []

    async def get_new_emails(self, since, max_emails=25):
        FakeReader.since.append(since)
        return INBOX

    async def get_attachments(self, mid):
        return [{"name": "boleto.pdf", "contentBytes": base64.b64encode(b"%PDF-1.4 x").decode()}]

    async def mark_as_read(self, mid):
        FakeReader.marked.append(mid)

    def parse_email(self, raw):
        return _RealReader.parse_email(None, raw)

    async def close(self):
        pass


class FakeClassifier:
    calls = []

    def classify_email(self, e):
        FakeClassifier.calls.append(e["message_id"])
        if "urgente" in e["subject"].lower():
            return {"priority": "CRITICO", "category": "Pagamento", "summary": "Aprovar pagamento hoje.",
                    "keywords_found": ["urgente"], "is_spam": False, "action_required": True}
        return {"priority": "MEDIO", "category": "Relatório", "summary": "Relatório.",
                "keywords_found": [], "is_spam": False, "action_required": False}

    def extract_invoice_data(self, t):
        return {"tipo": "boleto", "valor": "100,00"}

    def summarize_pdf(self, t):
        return ""


class FakeWhatsApp:
    sent = []

    def format_message(self, e, a):
        return _RealWhatsApp.format_message(None, e, a)

    async def send_email_notification(self, e, a):
        FakeWhatsApp.sent.append(e["message_id"])
        return {"success": True, "external_id": "wa-1"}

    async def close(self):
        pass


def test_full_cycle(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", DB_URL)
    from app.config import settings
    monkeypatch.setattr(settings, "ATTACHMENTS_BASE_PATH", str(tmp_path))

    import app.db.database as database
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    engine = create_async_engine(DB_URL, poolclass=NullPool)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))

    import app.services.email_reader as er
    import app.services.ai_classifier as ac
    import app.services.whatsapp_sender as ws
    monkeypatch.setattr(er, "OutlookEmailReader", FakeReader)
    monkeypatch.setattr(ac, "AIClassifier", FakeClassifier)
    monkeypatch.setattr(ws, "WhatsAppSender", FakeWhatsApp)

    from app.services.attachment_handler import AttachmentHandler
    real_save = AttachmentHandler.save_attachments

    async def save_with_text(self, parsed, raw):
        saved = await real_save(self, parsed, raw)
        for a in saved:
            a["pdf_text"] = "Boleto bancário " * 10
        return saved
    monkeypatch.setattr(AttachmentHandler, "save_attachments", save_with_text)

    from app.workers.tasks import _check_new_emails_async

    import app.models  # noqa: F401  (registra tabelas no metadata)

    async def reset():
        async with engine.begin() as c:
            await c.run_sync(database.Base.metadata.drop_all)
            await c.run_sync(database.Base.metadata.create_all)
    asyncio.run(reset())

    stats = asyncio.run(_check_new_emails_async())
    assert stats["emails_processed"] == 2
    assert stats["emails_ignored"] == 2
    assert stats["attachments_saved"] == 1
    assert stats["notifications_sent"] == 1
    assert stats["errors"] == 0
    assert FakeClassifier.calls == ["m1", "m4"]       # newsletter/bloqueado não gastam IA
    assert FakeWhatsApp.sent == ["m1"]                 # só CRÍTICO/ALTO
    assert set(FakeReader.marked) == {"m1", "m2", "m3", "m4"}
    assert (tmp_path / "2026" / "05" / "26" / "financeiro" / "boleto.pdf").exists()

    # Dados extraídos do boleto chegam ao banco
    async def stored_invoice():
        from sqlalchemy import select
        from app.models.email import EmailAttachment
        async with database.AsyncSessionLocal() as db:
            return (await db.execute(select(EmailAttachment.invoice_data))).scalar()
    assert asyncio.run(stored_invoice())["tipo"] == "boleto"

    # Segunda execução: nada duplicado
    stats2 = asyncio.run(_check_new_emails_async())
    assert stats2["emails_processed"] == 0
    assert FakeWhatsApp.sent == ["m1"]

    # Corte de leitura: 24 h antes da primeira execução, e não anda com o relógio
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import text
    first = datetime.now(timezone.utc) - timedelta(hours=24)
    assert abs((FakeReader.since[0] - first).total_seconds()) < 60

    async def age_logs():
        async with engine.begin() as c:
            await c.execute(text("UPDATE processing_logs SET timestamp = timestamp - interval '5 days'"))
    asyncio.run(age_logs())
    asyncio.run(_check_new_emails_async())
    assert abs((FakeReader.since[-1] - (first - timedelta(days=5))).total_seconds()) < 60

    # Falha ao baixar anexo: o alerta sai e o erro fica registrado
    asyncio.run(reset())
    FakeWhatsApp.sent.clear()
    real_attachments = FakeReader.get_attachments

    async def broken(self, mid):
        raise RuntimeError("graph 503")
    monkeypatch.setattr(FakeReader, "get_attachments", broken)
    asyncio.run(_check_new_emails_async())
    monkeypatch.setattr(FakeReader, "get_attachments", real_attachments)
    assert FakeWhatsApp.sent == ["m1"]

    async def stored_failure():
        async with engine.connect() as c:
            body = (await c.execute(text("SELECT message_body FROM notification_logs"))).scalar()
            errors = (await c.execute(text(
                "SELECT count(*) FROM processing_logs WHERE error_message = 'graph 503'"))).scalar()
            return body, errors
    body, errors = asyncio.run(stored_failure())
    assert "falha ao salvar" in body and errors == 1

    # Ciclos simultâneos: só um roda, sem WhatsApp duplicado
    asyncio.run(reset())
    FakeWhatsApp.sent.clear()
    real_fetch = FakeReader.get_new_emails

    async def slow_fetch(self, since, max_emails=25):
        await asyncio.sleep(0.3)
        return await real_fetch(self, since, max_emails)
    monkeypatch.setattr(FakeReader, "get_new_emails", slow_fetch)

    async def overlap():
        return await asyncio.gather(_check_new_emails_async(), _check_new_emails_async())
    results = asyncio.run(overlap())
    assert sum(1 for r in results if r.get("skipped")) == 1
    assert FakeWhatsApp.sent == ["m1"]

    # Reenvio: falha de ontem à noite (< 24 h) é reenviada, mais antiga não
    async def resend(self, notif, email=None):
        FakeWhatsApp.resent.append(email.message_id)
        return {"success": True, "external_id": "wa-2"}
    FakeWhatsApp.resent = []
    monkeypatch.setattr(FakeWhatsApp, "resend", resend, raising=False)
    from app.workers.tasks import _retry_failed_async

    async def fail_at(age):
        async with engine.begin() as c:
            await c.execute(text("UPDATE email_records SET whatsapp_sent = false"))
            await c.execute(text(
                f"UPDATE notification_logs SET status = 'FAILED', created_at = now() - interval '{age}'"))

    async def flagged():
        async with engine.connect() as c:
            return (await c.execute(text(
                "SELECT whatsapp_sent FROM email_records WHERE message_id = 'm1'"))).scalar()

    asyncio.run(fail_at("25 hours"))
    assert asyncio.run(_retry_failed_async())["retried"] == 0
    asyncio.run(fail_at("23 hours"))
    assert asyncio.run(_retry_failed_async())["retried"] == 1
    assert FakeWhatsApp.resent == ["m1"] and asyncio.run(flagged()) is True

    # Leitura parada: avisa na 3ª falha seguida, sem repetir, e rearma após voltar
    asyncio.run(reset())
    outages = []

    async def send_outage_alert(self, reason):
        outages.append(reason)
        return await _RealWhatsApp.send_outage_alert(self, reason)

    async def _send_message(self, to, body, variables=None):
        return {"success": True, "external_id": "wa-3"}
    monkeypatch.setattr(FakeWhatsApp, "send_outage_alert", send_outage_alert, raising=False)
    monkeypatch.setattr(FakeWhatsApp, "_send_message", _send_message, raising=False)

    def expired_secret():
        raise RuntimeError("AADSTS7000222: segredo expirado")

    def fail_cycles(n):
        monkeypatch.setattr(er, "OutlookEmailReader", expired_secret)
        for _ in range(n):
            assert "AADSTS7000222" in asyncio.run(_check_new_emails_async())["error"]
        monkeypatch.setattr(er, "OutlookEmailReader", FakeReader)

    fail_cycles(2)
    assert outages == []
    fail_cycles(3)
    assert len(outages) == 1 and "AADSTS7000222" in outages[0]
    asyncio.run(_check_new_emails_async())
    fail_cycles(2)
    assert len(outages) == 1
    fail_cycles(1)
    assert len(outages) == 2

    # O painel reflete a última leitura
    from app.api.routes.dashboard import health_check

    async def outlook_status():
        async with database.AsyncSessionLocal() as db:
            return (await health_check(db))["services"]["outlook"]["status"]
    assert asyncio.run(outlook_status()) == "error"
    asyncio.run(_check_new_emails_async())
    assert asyncio.run(outlook_status()) == "ok"

    # Resumo diário conta os erros de verdade
    daily = []

    async def send_daily_summary(self, stats):
        daily.append(stats)
    monkeypatch.setattr(FakeWhatsApp, "send_daily_summary", send_daily_summary, raising=False)
    from app.workers.tasks import _send_daily_summary_async
    asyncio.run(_send_daily_summary_async())
    assert daily[0]["errors"] == 8

    # Às 8h o resumo cobre as 24 h anteriores, inclusive o expediente da véspera
    async def processed(ago):
        async with engine.begin() as c:
            await c.execute(text(f"UPDATE email_records SET processed_at = now() - interval '{ago}'"))
            return (await c.execute(text("SELECT count(*) FROM email_records"))).scalar()

    count = asyncio.run(processed("23 hours"))
    asyncio.run(_send_daily_summary_async())
    assert count > 0 and daily[1]["total"] == count
    asyncio.run(processed("25 hours"))
    asyncio.run(_send_daily_summary_async())
    assert daily[2]["total"] == 0
