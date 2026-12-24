"""
Pré-filtro determinístico executado ANTES da IA e ajuste de prioridade DEPOIS dela.

- Ignora remetentes bloqueados e newsletters (cabeçalhos List-Unsubscribe, Precedence: bulk,
  Auto-Submitted: auto-replied) sem gastar chamadas à Claude API.
- Garante prioridade mínima ALTO para remetentes VIP.
- Eleva a prioridade de mensagens críticas recebidas fora do horário comercial
  e de e-mails marcados como "importância alta" no Outlook.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional, Tuple
from zoneinfo import ZoneInfo

from app.config import settings

PRIORITY_ORDER = ["BAIXO", "MEDIO", "ALTO", "CRITICO"]

BULK_HEADERS = {
    "list-unsubscribe": None,
    "list-id": None,
    "precedence": {"bulk", "list", "junk"},
    # Só respostas automáticas (férias etc.). "auto-generated" e X-Auto-Response-Suppress
    # também marcam alertas de monitoramento, boletos e avisos de sistema: a IA decide.
    "auto-submitted": {"auto-replied"},
}


def priority_rank(priority: str) -> int:
    try:
        return PRIORITY_ORDER.index(priority)
    except ValueError:
        return 0


def max_priority(a: str, b: str) -> str:
    return a if priority_rank(a) >= priority_rank(b) else b


def sender_matches(sender_email: str, patterns: Iterable[str]) -> bool:
    """Aceita e-mails completos (a@b.com) ou domínios (@b.com / b.com)."""
    sender = (sender_email or "").strip().lower()
    if not sender:
        return False
    domain = sender.split("@")[-1]
    for raw in patterns:
        pattern = raw.strip().lower()
        if not pattern:
            continue
        if "@" in pattern and not pattern.startswith("@"):
            if sender == pattern:
                return True
        else:
            dom = pattern.lstrip("@")
            if domain == dom or domain.endswith("." + dom):
                return True
    return False


def detect_bulk_headers(headers: Optional[Dict[str, str]]) -> Optional[str]:
    """Retorna o nome do cabeçalho que indica envio em massa/automático, se houver."""
    if not headers:
        return None
    for name, values in BULK_HEADERS.items():
        value = headers.get(name)
        if value is None:
            continue
        if values is None or value.strip().lower() in values:
            return name
    return None


def pre_filter(email: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Decide se o e-mail deve ser ignorado sem chamar a IA.

    Returns:
        (ignorar, motivo)
    """
    sender = email.get("sender_email", "")
    if sender_matches(sender, settings.VIP_SENDERS):
        return False, ""
    if sender_matches(sender, settings.BLOCKED_SENDERS):
        return True, "remetente_bloqueado"
    header = detect_bulk_headers(email.get("headers"))
    if header:
        return True, f"envio_em_massa:{header}"
    return False, ""


def is_business_hours(when: Optional[datetime]) -> bool:
    when = when or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    local = when.astimezone(ZoneInfo(settings.TIMEZONE))
    if local.weekday() >= 5:
        return False
    return settings.BUSINESS_HOURS_START <= local.hour < settings.BUSINESS_HOURS_END


def adjust_priority(email: Dict[str, Any], ai_result: Dict[str, Any]) -> Dict[str, Any]:
    """Aplica regras corporativas sobre a prioridade sugerida pela IA."""
    result = dict(ai_result)
    priority = result.get("priority", "BAIXO")
    reasons = []

    if sender_matches(email.get("sender_email", ""), settings.VIP_SENDERS):
        new = max_priority(priority, "ALTO")
        if new != priority:
            reasons.append("remetente VIP")
        priority = new
        result["is_spam"] = False

    if (email.get("importance") or "").lower() == "high" and priority == "MEDIO":
        priority = "ALTO"
        reasons.append("importância alta no Outlook")

    if (
        priority == "ALTO"
        and result.get("action_required")
        and not is_business_hours(email.get("received_at"))
    ):
        priority = "CRITICO"
        reasons.append("ação exigida fora do horário comercial")

    result["priority"] = priority
    if reasons:
        result["priority_reasons"] = reasons
    return result


def should_notify(priority: str) -> bool:
    return priority_rank(priority) >= priority_rank(settings.NOTIFY_MIN_PRIORITY)
