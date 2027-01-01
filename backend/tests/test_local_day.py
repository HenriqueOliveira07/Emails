from datetime import datetime, timezone

from app.utils.local_time import local_day_start


def test_day_starts_at_local_midnight_not_utc():
    # 22h de 01/01 em Brasília já é 02/01 em UTC; o painel deve continuar em 01/01
    start = local_day_start(datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc))
    assert start.date().isoformat() == "2027-01-01"
    assert start.astimezone(timezone.utc) == datetime(2027, 1, 1, 3, 0, tzinfo=timezone.utc)
