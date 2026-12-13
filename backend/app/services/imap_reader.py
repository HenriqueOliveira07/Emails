"""
Leitura de e-mails via IMAP (Gmail, Exchange on-premises, provedores genéricos).

Expõe a mesma interface do OutlookEmailReader, de forma que o pipeline
(Celery task) funcione sem alterações independentemente do provedor.

Gmail: habilite IMAP e use uma "senha de app" (conta com 2FA).
"""
import asyncio
import base64
import email
import email.policy
import imaplib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from typing import Any, Dict, List, Optional

import structlog

from app.config import settings

logger = structlog.get_logger(__name__)


class IMAPEmailReader:
    """Lê e-mails não lidos via IMAP/SSL. Operações bloqueantes rodam em thread."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        folder: Optional[str] = None,
    ) -> None:
        provider = (settings.EMAIL_PROVIDER or "").lower()
        self._host = host or settings.IMAP_HOST or ("imap.gmail.com" if provider == "gmail" else "")
        self._port = port or settings.IMAP_PORT
        self._username = username or settings.IMAP_USERNAME
        self._password = password or settings.IMAP_PASSWORD
        self._folder = folder or settings.IMAP_FOLDER
        self._conn: Optional[imaplib.IMAP4_SSL] = None
        # Cache UID -> mensagem parseada (evita baixar duas vezes para anexos)
        self._cache: Dict[str, EmailMessage] = {}

    # ------------------------------------------------------------------ conexão
    def _connect(self) -> imaplib.IMAP4_SSL:
        if self._conn is None:
            if not self._host:
                raise RuntimeError("IMAP_HOST não configurado")
            conn = imaplib.IMAP4_SSL(self._host, self._port)
            conn.login(self._username, self._password)
            conn.select(self._folder)
            self._conn = conn
            logger.info("imap_connected", host=self._host, folder=self._folder)
        return self._conn

    # ------------------------------------------------------------------ leitura
    def _fetch_unseen(self, max_emails: int) -> List[Dict[str, Any]]:
        conn = self._connect()
        typ, data = conn.uid("search", None, "UNSEEN")
        if typ != "OK":
            raise RuntimeError(f"IMAP search falhou: {typ}")
        uids = data[0].split()[-max_emails:]  # mais recentes
        result = []
        for uid in reversed(uids):
            # BODY.PEEK não altera a flag \\Seen — só marcamos após persistir
            typ, msg_data = conn.uid("fetch", uid, "(BODY.PEEK[])")
            if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            raw_bytes = msg_data[0][1]
            uid_s = uid.decode()
            msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
            self._cache[uid_s] = msg
            result.append({"uid": uid_s, "message": msg})
        logger.info("emails_fetched", count=len(result), provider="imap")
        return result

    async def get_new_emails(self, max_emails: int = 25) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._fetch_unseen, max_emails)

    async def get_attachments(self, message_id: str) -> List[Dict[str, Any]]:
        """Retorna anexos no mesmo formato da Graph API (name/contentType/contentBytes)."""
        uid = message_id.split(":", 1)[-1]
        msg = self._cache.get(uid)
        if msg is None:
            return []
        return self.extract_attachments(msg)

    @staticmethod
    def extract_attachments(msg: EmailMessage) -> List[Dict[str, Any]]:
        out = []
        for part in msg.iter_attachments():
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            out.append({
                "name": part.get_filename() or "arquivo_sem_nome",
                "contentType": part.get_content_type(),
                "contentBytes": base64.b64encode(payload).decode(),
                "size": len(payload),
            })
        return out

    def _mark_seen(self, uid: str) -> None:
        self._connect().uid("store", uid, "+FLAGS", "(\\Seen)")

    async def mark_as_read(self, message_id: str) -> None:
        uid = message_id.split(":", 1)[-1]
        await asyncio.to_thread(self._mark_seen, uid)

    # ------------------------------------------------------------------ parsing
    def parse_email(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        msg: EmailMessage = raw["message"]
        uid: str = raw["uid"]

        sender_name, sender_email = parseaddr(str(msg.get("From", "")))
        recipients = [addr for _, addr in getaddresses([str(v) for v in msg.get_all("To", [])]) if addr]

        try:
            received_at = parsedate_to_datetime(str(msg.get("Date")))
            if received_at.tzinfo is None:
                received_at = received_at.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            received_at = datetime.now(timezone.utc)

        body_part = msg.get_body(preferencelist=("plain", "html"))
        body = ""
        body_type = "text"
        if body_part is not None:
            try:
                body = body_part.get_content()
            except Exception:
                body = ""
            body_type = "html" if body_part.get_content_type() == "text/html" else "text"

        preview_src = body
        if body_type == "html":
            from app.utils.sanitizer import html_to_text
            preview_src = html_to_text(body)

        has_attachments = any(True for _ in msg.iter_attachments())
        importance_hdr = str(msg.get("Importance", "") or msg.get("X-Priority", "")).lower()
        importance = "high" if importance_hdr.startswith(("high", "1")) else "normal"

        # Message-ID estável e único por caixa; prefixo evita colisão com IDs do Graph
        message_id = f"imap:{uid}"
        return {
            "message_id": message_id,
            "subject": str(msg.get("Subject") or "(Sem assunto)"),
            "sender_email": sender_email,
            "sender_name": sender_name,
            "recipients": recipients,
            "body_preview": " ".join(preview_src.split())[:2000],
            "full_body": body,
            "body_type": body_type,
            "received_at": received_at,
            "has_attachments": has_attachments,
            "importance": importance,
            "conversation_id": str(msg.get("In-Reply-To") or msg.get("Message-ID") or ""),
            "raw_data": {
                "uid": uid,
                "rfc822_message_id": str(msg.get("Message-ID") or ""),
                "importance": importance,
            },
        }

    async def close(self) -> None:
        if self._conn is not None:
            try:
                await asyncio.to_thread(self._conn.logout)
            except Exception:
                pass
            self._conn = None
        self._cache.clear()
