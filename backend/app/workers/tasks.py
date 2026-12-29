"""
Tarefas Celery para processamento automático de e-mails.
"""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import structlog

from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


def run_async(coro):
    """Executa coroutine em contexto síncrono do Celery.

    Cada tarefa usa um event loop novo, e conexões asyncpg ficam presas ao loop
    em que foram abertas; por isso o pool é descartado antes de fechar o loop.
    """
    async def _run():
        from app.db import database
        try:
            return await coro
        finally:
            await database.engine.dispose()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_run())
    finally:
        loop.close()


@celery_app.task(
    bind=True,
    name="app.workers.tasks.check_new_emails",
    max_retries=3,
    default_retry_delay=30,
    soft_time_limit=300,
    time_limit=360,
)
def check_new_emails(self) -> Dict[str, Any]:
    """
    Tarefa principal: busca e-mails novos, classifica com IA,
    salva anexos e envia notificações WhatsApp.
    """
    return run_async(_check_new_emails_async())


# Identificador arbitrário do advisory lock do ciclo de leitura
CYCLE_LOCK_ID = 7_301_001


async def _check_new_emails_async() -> Dict[str, Any]:
    """Executa um ciclo, garantindo que só um rode por vez.

    O Beat dispara a cada 60 s, mas um ciclo pode durar minutos: sem a trava, dois
    workers leriam os mesmos não lidos e enviariam o WhatsApp em duplicidade.
    O advisory lock é da conexão, então some sozinho se o worker morrer.
    """
    from app.db import database
    from sqlalchemy import text

    async with database.engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        params = {"id": CYCLE_LOCK_ID}
        if not (await conn.execute(text("SELECT pg_try_advisory_lock(:id)"), params)).scalar():
            logger.info("cycle_skipped_already_running")
            return {"skipped": True}
        try:
            return await _run_cycle()
        finally:
            await conn.execute(text("SELECT pg_advisory_unlock(:id)"), params)


async def _reading_cutoff() -> datetime:
    """Data mínima dos e-mails lidos: primeira execução menos INITIAL_LOOKBACK_HOURS.

    Sem esse limite, a primeira execução marcaria como lida toda a caixa antiga e
    enviaria WhatsApp de e-mails de meses atrás. A referência é o primeiro log
    gravado (não a hora atual), então uma parada do sistema não perde e-mails.
    """
    from app.config import settings
    from app.db.database import AsyncSessionLocal
    from app.models.notification import ProcessingLog
    from sqlalchemy import func, select

    async with AsyncSessionLocal() as db:
        first_run = (await db.execute(select(func.min(ProcessingLog.timestamp)))).scalar()
    first_run = first_run or datetime.now(timezone.utc)
    if first_run.tzinfo is None:
        first_run = first_run.replace(tzinfo=timezone.utc)
    return first_run - timedelta(hours=settings.INITIAL_LOOKBACK_HOURS)


# Falhas seguidas de leitura antes de avisar (~3 min; ignora oscilações breves)
FETCH_FAILURES_BEFORE_ALERT = 3
# Repete o aviso uma vez por dia enquanto a leitura continuar parada
OUTAGE_ALERT_INTERVAL = timedelta(hours=24)


async def _report_fetch_failure(whatsapp, error: Exception) -> None:
    """Registra a falha de leitura e avisa por WhatsApp se ela persistir.

    Sem isso, um segredo do Azure expirado pararia o monitoramento em silêncio, e a
    ausência de alertas pareceria ausência de e-mails importantes.
    """
    from app.config import settings
    from app.db.database import AsyncSessionLocal
    from app.models.notification import (
        NotificationChannel, NotificationLog, NotificationStatus, ProcessingLog,
    )
    from app.services.log_service import LogService
    from app.services.whatsapp_sender import OUTAGE_ALERT_TITLE
    from sqlalchemy import func, select

    reason = str(error) or type(error).__name__
    async with AsyncSessionLocal() as db:
        await LogService(db).log_error("email_fetch", type(error).__name__, reason, {})
        await db.commit()

        last_ok = (await db.execute(
            select(func.max(ProcessingLog.timestamp)).where(ProcessingLog.action == "cycle_complete")
        )).scalar() or datetime.min.replace(tzinfo=timezone.utc)
        failures = (await db.execute(
            select(func.count(ProcessingLog.id)).where(
                ProcessingLog.action == "email_fetch", ProcessingLog.timestamp > last_ok
            )
        )).scalar() or 0
        if failures < FETCH_FAILURES_BEFORE_ALERT:
            return

        alerted = (await db.execute(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.message_body.contains(OUTAGE_ALERT_TITLE),
                NotificationLog.created_at > max(
                    last_ok, datetime.now(timezone.utc) - OUTAGE_ALERT_INTERVAL
                ),
            )
        )).scalar()
        if alerted:
            return

        body, result = await whatsapp.send_outage_alert(reason)
        sent = result.get("success", False)
        db.add(NotificationLog(
            channel=NotificationChannel.WHATSAPP,
            recipient=settings.WHATSAPP_TO_NUMBER,
            message_body=body,
            status=NotificationStatus.SENT if sent else NotificationStatus.FAILED,
            sent_at=datetime.now(timezone.utc) if sent else None,
            error_message=result.get("error", ""),
            external_id=result.get("external_id", ""),
        ))
        await db.commit()


async def _run_cycle() -> Dict[str, Any]:
    from app.config import settings
    from app.db.database import AsyncSessionLocal
    from app.models.email import EmailRecord, EmailAttachment, PriorityLevel
    from app.models.notification import NotificationLog, NotificationChannel, NotificationStatus
    from app.services.email_reader import OutlookEmailReader
    from app.services.ai_classifier import AIClassifier
    from app.services.whatsapp_sender import WhatsAppSender
    from app.services.attachment_handler import AttachmentHandler
    from app.services.log_service import LogService
    from app.services.email_filter import adjust_priority, pre_filter, should_notify
    from sqlalchemy import select

    cycle_start = time.monotonic()
    stats = {
        "emails_processed": 0,
        "emails_ignored": 0,
        "attachments_saved": 0,
        "notifications_sent": 0,
        "errors": 0,
    }

    reader = None
    classifier = AIClassifier()
    whatsapp = WhatsAppSender()
    att_handler = AttachmentHandler()

    try:
        # A criação já consulta o Azure e falha se o tenant for inválido
        reader = OutlookEmailReader()
        raw_emails = await reader.get_new_emails(
            since=await _reading_cutoff(), max_emails=settings.MAX_EMAILS_PER_BATCH
        )
    except Exception as e:
        logger.error("email_fetch_failed", error=str(e))
        try:
            await _report_fetch_failure(whatsapp, e)
        finally:
            if reader:
                await reader.close()
            await whatsapp.close()
        return {"error": str(e), **stats}

    async with AsyncSessionLocal() as db:
        log_svc = LogService(db)

        for raw in raw_emails:
            email_start = time.monotonic()
            try:
                parsed = reader.parse_email(raw)
                message_id = parsed["message_id"]

                # Verificar duplicata
                existing = await db.execute(
                    select(EmailRecord).where(EmailRecord.message_id == message_id)
                )
                if existing.scalar_one_or_none():
                    # Já persistido, mas a marcação como lido falhou antes: tenta de novo
                    # para que ele não ocupe o lote dos próximos ciclos
                    await reader.mark_as_read(message_id)
                    continue

                # Pré-filtro determinístico (bloqueados / newsletters) sem gastar IA
                ignore, reason = pre_filter(parsed)
                if ignore:
                    try:
                        await reader.mark_as_read(message_id)
                    except Exception:
                        pass
                    await log_svc.log_email_ignored(message_id, parsed["sender_email"], reason)
                    await db.commit()
                    stats["emails_ignored"] += 1
                    continue

                # Classificar com IA + regras corporativas (VIP, horário, importância)
                ai_result = adjust_priority(parsed, classifier.classify_email(parsed))

                if ai_result.get("is_spam"):
                    try:
                        await reader.mark_as_read(message_id)
                    except Exception:
                        pass
                    await log_svc.log_email_ignored(message_id, parsed["sender_email"], "spam")
                    await db.commit()
                    stats["emails_ignored"] += 1
                    continue

                # Processar anexos
                attachments_data = []
                if parsed.get("has_attachments"):
                    try:
                        raw_attachments = await reader.get_attachments(message_id)
                        attachments_data = await att_handler.save_attachments(parsed, raw_attachments)
                    except Exception as e:
                        # Avisa mesmo assim: o alerta não pode esperar pelo anexo
                        logger.warning("attachment_processing_failed", error=str(e))
                        parsed["attachments_failed"] = True
                        await log_svc.log_error(
                            "attachments", type(e).__name__, str(e), {"message_id": message_id}
                        )

                # Resumo inteligente de PDFs + extração de boletos/NF
                for att in attachments_data:
                    text = att.get("pdf_text") or att.get("ocr_text")
                    if text and len(text) > 50:
                        try:
                            att["invoice_data"] = classifier.extract_invoice_data(text)
                            if att.get("pdf_text"):
                                att["invoice_data"]["resumo"] = classifier.summarize_pdf(text)
                        except Exception as e:
                            logger.warning("attachment_ai_failed", error=str(e))

                # Mapeamento de prioridade
                priority_map = {
                    "CRITICO": PriorityLevel.CRITICAL,
                    "ALTO": PriorityLevel.HIGH,
                    "MEDIO": PriorityLevel.MEDIUM,
                    "BAIXO": PriorityLevel.LOW,
                }
                priority = priority_map.get(ai_result.get("priority", "BAIXO"), PriorityLevel.LOW)

                duration_ms = (time.monotonic() - email_start) * 1000

                # Salvar e-mail no banco
                email_record = EmailRecord(
                    message_id=message_id,
                    subject=parsed["subject"],
                    sender_email=parsed["sender_email"],
                    sender_name=parsed["sender_name"],
                    recipients=parsed["recipients"],
                    body_preview=parsed["body_preview"],
                    full_body=parsed.get("full_body", ""),
                    received_at=parsed["received_at"],
                    processed_at=datetime.now(timezone.utc),
                    priority=priority,
                    category=ai_result.get("category", "Geral"),
                    ai_summary=ai_result.get("summary", ""),
                    keywords_found=ai_result.get("keywords_found", []),
                    action_required=ai_result.get("action_required", False),
                    is_spam=False,
                    has_attachments=bool(attachments_data) or parsed.get("attachments_failed", False),
                    attachment_count=len(attachments_data),
                    processing_time_ms=duration_ms,
                    raw_data=parsed.get("raw_data", {}),
                )
                db.add(email_record)
                await db.flush()

                # Salvar anexos no banco
                for att in attachments_data:
                    att_record = EmailAttachment(
                        email_id=email_record.id,
                        filename=att["filename"],
                        original_filename=att["original_filename"],
                        file_path=att["file_path"],
                        file_size=att["file_size"],
                        file_type=att["file_type"],
                        ocr_text=att.get("ocr_text", ""),
                        pdf_text=att.get("pdf_text", ""),
                        invoice_data=att.get("invoice_data", {}),
                    )
                    db.add(att_record)
                    stats["attachments_saved"] += 1
                    await log_svc.log_attachment_saved(
                        email_record.id, att["filename"], att["file_path"], att["file_size"]
                    )

                # Enviar WhatsApp conforme prioridade mínima configurada
                whatsapp_sent = False
                if should_notify(ai_result.get("priority", "BAIXO")):
                    parsed["attachment_count"] = len(attachments_data)
                    wa_result = await whatsapp.send_email_notification(parsed, ai_result)
                    whatsapp_sent = wa_result.get("success", False)

                    notif = NotificationLog(
                        email_id=email_record.id,
                        channel=NotificationChannel.WHATSAPP,
                        recipient=settings.WHATSAPP_TO_NUMBER,
                        message_body=whatsapp.format_message(parsed, ai_result),
                        status=NotificationStatus.SENT if whatsapp_sent else NotificationStatus.FAILED,
                        sent_at=datetime.now(timezone.utc) if whatsapp_sent else None,
                        error_message=wa_result.get("error", ""),
                        external_id=wa_result.get("external_id", ""),
                    )
                    db.add(notif)

                    if whatsapp_sent:
                        email_record.whatsapp_sent = True
                        email_record.whatsapp_sent_at = datetime.now(timezone.utc)
                        stats["notifications_sent"] += 1

                    await log_svc.log_whatsapp_sent(
                        email_record.id,
                        settings.WHATSAPP_TO_NUMBER,
                        ai_result.get("priority", ""),
                        whatsapp_sent,
                        wa_result.get("external_id", ""),
                        wa_result.get("error", ""),
                    )

                await log_svc.log_email_processed(
                    message_id,
                    parsed["sender_email"],
                    parsed["subject"],
                    ai_result.get("priority", ""),
                    duration_ms,
                )
                await db.commit()
                stats["emails_processed"] += 1

                # Só marca como lido depois de persistido: falhas serão reprocessadas
                try:
                    await reader.mark_as_read(message_id)
                except Exception as e:
                    logger.warning("mark_as_read_failed", error=str(e))

            except Exception as e:
                logger.error("email_processing_error", error=str(e))
                stats["errors"] += 1
                await db.rollback()
                try:
                    await log_svc.log_error(
                        "email_processing", type(e).__name__, str(e), {"message_id": raw.get("id", "")}
                    )
                    await db.commit()
                except Exception:
                    await db.rollback()

        await db.commit()

        cycle_ms = (time.monotonic() - cycle_start) * 1000
        await log_svc.log_cycle_complete(
            stats["emails_processed"],
            stats["emails_ignored"],
            stats["attachments_saved"],
            stats["notifications_sent"],
            cycle_ms,
        )
        await db.commit()

    await reader.close()
    await whatsapp.close()
    logger.info("cycle_done", **stats)
    return stats


@celery_app.task(name="app.workers.tasks.send_daily_summary")
def send_daily_summary() -> Dict[str, Any]:
    return run_async(_send_daily_summary_async())


async def _send_daily_summary_async() -> Dict[str, Any]:
    from app.db.database import AsyncSessionLocal
    from app.models.email import EmailRecord, PriorityLevel
    from app.models.email import EmailAttachment
    from app.models.notification import NotificationLog, NotificationStatus, ProcessingLog
    from app.services.whatsapp_sender import WhatsAppSender
    from sqlalchemy import func, select
    from datetime import date

    today_start = datetime.combine(date.today(), datetime.min.time()).replace(tzinfo=timezone.utc)

    async with AsyncSessionLocal() as db:
        total = (await db.execute(
            select(func.count(EmailRecord.id)).where(EmailRecord.processed_at >= today_start)
        )).scalar() or 0

        critical = (await db.execute(
            select(func.count(EmailRecord.id)).where(
                EmailRecord.processed_at >= today_start,
                EmailRecord.priority == PriorityLevel.CRITICAL,
            )
        )).scalar() or 0

        high = (await db.execute(
            select(func.count(EmailRecord.id)).where(
                EmailRecord.processed_at >= today_start,
                EmailRecord.priority == PriorityLevel.HIGH,
            )
        )).scalar() or 0

        medium = (await db.execute(
            select(func.count(EmailRecord.id)).where(
                EmailRecord.processed_at >= today_start,
                EmailRecord.priority == PriorityLevel.MEDIUM,
            )
        )).scalar() or 0

        low = (await db.execute(
            select(func.count(EmailRecord.id)).where(
                EmailRecord.processed_at >= today_start,
                EmailRecord.priority == PriorityLevel.LOW,
            )
        )).scalar() or 0

        attachments = (await db.execute(
            select(func.count(EmailAttachment.id)).join(EmailRecord).where(
                EmailRecord.processed_at >= today_start
            )
        )).scalar() or 0

        notifications = (await db.execute(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.created_at >= today_start,
                NotificationLog.status == NotificationStatus.SENT,
            )
        )).scalar() or 0

        errors = (await db.execute(
            select(func.count(ProcessingLog.id)).where(
                ProcessingLog.timestamp >= today_start, ProcessingLog.success.is_(False)
            )
        )).scalar() or 0

    stats = {
        "total": total,
        "critical": critical,
        "high": high,
        "medium": medium,
        "low": low,
        "attachments": attachments,
        "notifications": notifications,
        "errors": errors,
    }

    sender = WhatsAppSender()
    await sender.send_daily_summary(stats)
    await sender.close()
    return stats


@celery_app.task(name="app.workers.tasks.retry_failed_notifications")
def retry_failed_notifications() -> Dict[str, Any]:
    return run_async(_retry_failed_async())


async def _retry_failed_async() -> Dict[str, Any]:
    from app.db.database import AsyncSessionLocal
    from app.models.notification import NotificationLog, NotificationStatus
    from app.models.email import EmailRecord
    from app.services.whatsapp_sender import WhatsAppSender
    from sqlalchemy import select

    # Janela corrida: com "hoje" em UTC, falhas das 20h59 deixavam de ser reenviadas às 21h
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    retried = 0

    async with AsyncSessionLocal() as db:
        failed = (await db.execute(
            select(NotificationLog).where(
                NotificationLog.status == NotificationStatus.FAILED,
                NotificationLog.retry_count < 3,
                NotificationLog.created_at >= cutoff,
            )
        )).scalars().all()

        sender = WhatsAppSender()
        for notif in failed:
            try:
                email = await db.get(EmailRecord, notif.email_id) if notif.email_id else None
                result = await sender.resend(notif, email)
                if result.get("success"):
                    notif.status = NotificationStatus.SENT
                    notif.sent_at = datetime.now(timezone.utc)
                    notif.external_id = result.get("external_id", "")
                    if email:
                        email.whatsapp_sent = True
                        email.whatsapp_sent_at = notif.sent_at
                    retried += 1
                else:
                    notif.retry_count += 1
                    notif.error_message = result.get("error", "")
            except Exception as e:
                notif.retry_count += 1
                notif.error_message = str(e)

        await db.commit()
        await sender.close()

    return {"retried": retried, "total_failed": len(failed)}


@celery_app.task(name="app.workers.tasks.cleanup_old_logs")
def cleanup_old_logs() -> Dict[str, Any]:
    return run_async(_cleanup_async())


async def _cleanup_async() -> Dict[str, Any]:
    from app.db.database import AsyncSessionLocal
    from app.models.notification import ProcessingLog
    from app.config import settings
    from sqlalchemy import delete

    cutoff = datetime.now(timezone.utc) - timedelta(days=settings.LOG_RETENTION_DAYS)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            delete(ProcessingLog).where(ProcessingLog.timestamp < cutoff)
        )
        deleted = result.rowcount
        await db.commit()

    logger.info("logs_cleaned", deleted=deleted, cutoff=cutoff.isoformat())
    return {"deleted": deleted}
