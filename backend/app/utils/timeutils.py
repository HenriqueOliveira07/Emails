"""Conversão de datas para o fuso horário configurado (padrão: America/Sao_Paulo)."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.config import settings


def local_tz():
    try:
        return ZoneInfo(settings.TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def to_local(dt: datetime | None) -> datetime:
    """Converte para o fuso local; datas sem tz são tratadas como UTC."""
    if dt is None:
        return datetime.now(local_tz())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(local_tz())
