import asyncio
from unittest.mock import AsyncMock, patch

from app.workers.tasks import run_async


def test_run_async_disposes_engine_each_run():
    """Cada execução Celery cria um loop novo; o pool precisa ser descartado nele."""
    with patch("app.db.database.engine") as engine:
        engine.dispose = AsyncMock()

        async def work():
            return asyncio.get_running_loop()

        loop1 = run_async(work())
        loop2 = run_async(work())
        assert loop1 is not loop2
        assert engine.dispose.await_count == 2
