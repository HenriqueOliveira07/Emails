"""
Envio de notificações via WhatsApp Business API.
Suporta Twilio e Meta (WhatsApp Business API direta).
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx
import structlog

from app.config import settings

logger = structlog.get_logger(__name__)

PRIORITY_TAGS = {
    "CRITICO": "CRÍTICO",
    "ALTO": "ALTO",
    "MEDIO": "MÉDIO",
    "BAIXO": "BAIXO",
}

EMAIL_ALERT_TITLE = "Novo e-mail importante recebido"
OUTAGE_ALERT_TITLE = "Monitoramento de e-mails parado"


def _template_value(value: str, limit: int) -> str:
    """Meta recusa variável vazia, com quebra de linha, tab ou espaços repetidos."""
    value = " ".join((value or "").split())
    return (value[: limit - 1] + "…" if len(value) > limit else value) or "-"


def _format_time(received_at: Optional[datetime]) -> str:
    tz = ZoneInfo(settings.TIMEZONE)
    if not isinstance(received_at, datetime):
        received_at = datetime.now(timezone.utc)
    elif received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=timezone.utc)
    return received_at.astimezone(tz).strftime("%d/%m/%Y %H:%M")


def _http_error(e: httpx.HTTPError) -> str:
    """O motivo da recusa (ex.: fora da janela de 24 h) só vem no corpo da resposta."""
    if isinstance(e, httpx.HTTPStatusError):
        return f"HTTP {e.response.status_code}: {e.response.text[:500]}"
    return str(e) or type(e).__name__


class WhatsAppSender:
    """Envia notificações via WhatsApp."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(timeout=15.0)
        self._provider = settings.WHATSAPP_PROVIDER.lower()

    def format_message(self, email_data: Dict[str, Any], ai_result: Dict[str, Any]) -> str:
        """Formata a mensagem de notificação no padrão corporativo."""
        priority_raw = ai_result.get("priority", "BAIXO")

        sender_name = email_data.get("sender_name", "")
        sender_email = email_data.get("sender_email", "")
        remetente = f"{sender_name} <{sender_email}>" if sender_name else sender_email

        horario = _format_time(email_data.get("received_at"))

        subject = email_data.get("subject", "(Sem assunto)")
        summary = (ai_result.get("summary") or email_data.get("body_preview", ""))[:400]
        has_attachments = email_data.get("has_attachments", False)
        attachment_count = email_data.get("attachment_count", 0)
        action_required = ai_result.get("action_required", False)
        action_desc = ai_result.get("action_description", "")
        category = ai_result.get("category", "Geral")

        lines = [
            f"[{PRIORITY_TAGS.get(priority_raw, priority_raw)}]",
            EMAIL_ALERT_TITLE,
            "",
            f"Remetente: {remetente}",
            f"Assunto: {subject}",
            f"Categoria: {category}",
            f"Horário: {horario}",
            "",
            "Resumo:",
            summary,
        ]

        if action_required and action_desc:
            lines += ["", f"Ação necessária: {action_desc}"]

        if email_data.get("attachments_failed"):
            lines += ["", "Anexos: falha ao salvar, abra o e-mail original"]
        elif has_attachments:
            count_str = f"{attachment_count} arquivo(s)" if attachment_count else "arquivos"
            lines += ["", f"Anexos: {count_str}"]

        return "\n".join(lines)

    def template_variables(self, email_data: Dict[str, Any], ai_result: Dict[str, Any]) -> List[str]:
        """Variáveis {{1}}..{{6}} do template: prioridade, remetente, assunto, horário, resumo, anexos."""
        priority = ai_result.get("priority", "BAIXO")
        name, address = email_data.get("sender_name"), email_data.get("sender_email", "")
        if email_data.get("attachments_failed"):
            attachments = "falha ao salvar, abra o e-mail original"
        else:
            count = email_data.get("attachment_count") or 0
            attachments = f"{count} arquivo(s)" if count else "nenhum"
        # Os limites mantêm o texto final abaixo dos 1024 caracteres da Meta
        return [
            _template_value(PRIORITY_TAGS.get(priority, priority), 20),
            _template_value(f"{name} <{address}>" if name else address, 120),
            _template_value(email_data.get("subject", ""), 150),
            _format_time(email_data.get("received_at")),
            _template_value(ai_result.get("summary") or email_data.get("body_preview", ""), 400),
            attachments,
        ]

    async def send_email_notification(
        self, email_data: Dict[str, Any], ai_result: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Envia notificação de e-mail importante via WhatsApp."""
        message = self.format_message(email_data, ai_result)
        return await self._send_message(
            settings.WHATSAPP_TO_NUMBER, message, self.template_variables(email_data, ai_result)
        )

    async def resend(self, notif: Any, email: Any = None) -> Dict[str, Any]:
        """Reenvia uma notificação gravada; alerta de e-mail volta a usar o template."""
        variables = None
        if email is not None and EMAIL_ALERT_TITLE in notif.message_body.splitlines()[:2]:
            variables = self.template_variables(
                {
                    "sender_name": email.sender_name,
                    "sender_email": email.sender_email,
                    "subject": email.subject,
                    "received_at": email.received_at,
                    "body_preview": email.body_preview,
                    "attachment_count": email.attachment_count,
                    "attachments_failed": email.has_attachments and not email.attachment_count,
                },
                {"priority": email.priority.value, "summary": email.ai_summary},
            )
        return await self._send_message(notif.recipient, notif.message_body, variables)

    async def send_outage_alert(self, reason: str) -> Tuple[str, Dict[str, Any]]:
        """Avisa que a leitura do Outlook parou. Retorna o texto e o resultado do envio."""
        reason = _template_value(reason, 300)
        body = (
            f"[CRÍTICO]\n{OUTAGE_ALERT_TITLE}\n\n"
            "Não foi possível ler o Outlook nas últimas tentativas. "
            f"Novos e-mails não estão gerando alertas.\n\nMotivo: {reason}"
        )
        variables = [
            "CRÍTICO", "Sistema de monitoramento", OUTAGE_ALERT_TITLE, _format_time(None),
            f"Novos e-mails não estão gerando alertas. Motivo: {reason}", "nenhum",
        ]
        return body, await self._send_message(settings.WHATSAPP_TO_NUMBER, body, variables)

    async def send_daily_summary(self, stats: Dict[str, Any]) -> Dict[str, Any]:
        """Envia resumo diário via WhatsApp."""
        today = datetime.now(ZoneInfo(settings.TIMEZONE)).strftime("%d/%m/%Y")
        message = (
            f"RESUMO DIÁRIO — {today} (últimas 24 h)\n\n"
            f"E-mails processados: {stats.get('total', 0)}\n"
            f"Críticos: {stats.get('critical', 0)}\n"
            f"Alto: {stats.get('high', 0)}\n"
            f"Médio: {stats.get('medium', 0)}\n"
            f"Baixo/Spam: {stats.get('low', 0)}\n"
            f"Anexos salvos: {stats.get('attachments', 0)}\n"
            f"Notificações enviadas: {stats.get('notifications', 0)}\n"
            f"Erros: {stats.get('errors', 0)}"
        )
        return await self._send_message(settings.WHATSAPP_TO_NUMBER, message)

    async def _send_message(
        self, to: str, body: str, variables: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Envia via provedor configurado.

        Com `variables` e um template configurado, envia o template aprovado, o único
        formato entregue fora da janela de 24 h. Sem isso, envia texto livre.
        """
        if self._provider == "twilio":
            return await self._send_twilio(to, body, variables)
        return await self._send_meta(to, body, variables)

    async def _send_twilio(
        self, to: str, body: str, variables: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Envia via Twilio WhatsApp API."""
        url = (
            f"https://api.twilio.com/2010-04-01/Accounts/"
            f"{settings.TWILIO_ACCOUNT_SID}/Messages.json"
        )
        from_number = f"whatsapp:{settings.WHATSAPP_PHONE_NUMBER}"
        data = {"From": from_number, "To": f"whatsapp:{to}"}
        if variables and settings.TWILIO_CONTENT_SID:
            data["ContentSid"] = settings.TWILIO_CONTENT_SID
            data["ContentVariables"] = json.dumps(
                {str(i): v for i, v in enumerate(variables, 1)}, ensure_ascii=False
            )
        else:
            data["Body"] = body

        try:
            resp = await self._client.post(
                url,
                auth=(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN),
                data=data,
            )
            resp.raise_for_status()
            data = resp.json()
            logger.info("whatsapp_sent_twilio", sid=data.get("sid"), to=to)
            return {"success": True, "external_id": data.get("sid", ""), "provider": "twilio"}
        except httpx.HTTPError as e:
            error = _http_error(e)
            logger.error("whatsapp_twilio_error", error=error, to=to)
            return {"success": False, "error": error, "provider": "twilio"}

    async def _send_meta(
        self, to: str, body: str, variables: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """Envia via Meta WhatsApp Business API."""
        url = (
            f"https://graph.facebook.com/v19.0/"
            f"{settings.META_WHATSAPP_PHONE_NUMBER_ID}/messages"
        )
        headers = {
            "Authorization": f"Bearer {settings.META_WHATSAPP_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": to.lstrip("+"),
        }
        if variables and settings.META_WHATSAPP_TEMPLATE_NAME:
            payload["type"] = "template"
            payload["template"] = {
                "name": settings.META_WHATSAPP_TEMPLATE_NAME,
                "language": {"code": settings.META_WHATSAPP_TEMPLATE_LANGUAGE},
                "components": [{
                    "type": "body",
                    "parameters": [{"type": "text", "text": v} for v in variables],
                }],
            }
        else:
            payload["type"] = "text"
            payload["text"] = {"body": body}
        try:
            resp = await self._client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            msg_id = data.get("messages", [{}])[0].get("id", "")
            logger.info("whatsapp_sent_meta", message_id=msg_id, to=to)
            return {"success": True, "external_id": msg_id, "provider": "meta"}
        except httpx.HTTPError as e:
            error = _http_error(e)
            logger.error("whatsapp_meta_error", error=error, to=to)
            return {"success": False, "error": error, "provider": "meta"}

    async def close(self) -> None:
        await self._client.aclose()
