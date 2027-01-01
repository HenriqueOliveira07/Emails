"""Datas no fuso configurado (os containers rodam em UTC)."""
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

from app.config import settings


def local_day_start(now: Optional[datetime] = None) -> datetime:
    """Meia-noite do dia corrente no fuso TIMEZONE."""
    tz = ZoneInfo(settings.TIMEZONE)
    now = now.astimezone(tz) if now else datetime.now(tz)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)
