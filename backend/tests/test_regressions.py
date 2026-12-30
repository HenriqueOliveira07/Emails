"""Regressões que os testes com serviços simulados não detectavam."""
import os

import pytest


def test_msal_token_is_acquired_and_cached(monkeypatch):
    import app.services.email_reader as er

    calls = []

    class FakeApp:
        def __init__(self, **kwargs):
            pass

        def acquire_token_for_client(self, scopes):
            calls.append(scopes)
            return {"access_token": "tok", "expires_in": 3599}

    monkeypatch.setattr(er.msal, "ConfidentialClientApplication", FakeApp)
    auth = er.MSALAuthenticator()
    assert auth.get_token() == "tok"
    assert auth.get_token() == "tok"
    assert len(calls) == 1


@pytest.mark.skipif(not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL não definido")
def test_db_works_across_celery_task_loops(monkeypatch):
    """Cada tarefa Celery usa um event loop novo; o pool não pode vazar entre eles."""
    import app.db.database as database
    from app.config import settings
    from app.workers.tasks import run_async
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    engine = create_async_engine(
        os.environ["TEST_DATABASE_URL"], pool_size=settings.DATABASE_POOL_SIZE, pool_pre_ping=True
    )
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "AsyncSessionLocal", async_sessionmaker(engine))

    async def query():
        async with database.AsyncSessionLocal() as db:
            return (await db.execute(text("select 1"))).scalar()

    assert [run_async(query()) for _ in range(3)] == [1, 1, 1]


def test_graph_query_only_reads_since_cutoff(monkeypatch):
    """Sem data de corte, a primeira execução processaria toda a caixa antiga."""
    import asyncio
    from datetime import datetime, timezone

    import app.services.email_reader as er

    seen = {}

    async def fake_get(self, url, params=None):
        seen.update(params)
        return {"value": []}

    monkeypatch.setattr(er.OutlookEmailReader, "__init__", lambda self: None)
    monkeypatch.setattr(er.OutlookEmailReader, "_get", fake_get)
    since = datetime(2026, 12, 24, 9, 0, tzinfo=timezone.utc)
    asyncio.run(er.OutlookEmailReader().get_new_emails(since=since))
    assert seen["$filter"] == "receivedDateTime ge 2026-12-24T09:00:00Z and isRead eq false"


def test_persistent_throttling_is_reported_as_failure(monkeypatch):
    """429 contínuo não pode parecer "nenhum e-mail novo": o aviso de leitura parada depende do erro."""
    import asyncio

    import httpx

    import app.services.email_reader as er

    waits = []

    async def fake_sleep(seconds):
        waits.append(seconds)

    async def run():
        reader = er.OutlookEmailReader()
        reader._client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "7"}))
        )
        try:
            await reader._get("https://graph.example/messages")
        finally:
            await reader.close()

    monkeypatch.setattr(er.OutlookEmailReader, "__init__", lambda self: None)
    monkeypatch.setattr(er.OutlookEmailReader, "_headers", lambda self: {})
    monkeypatch.setattr(er.asyncio, "sleep", fake_sleep)
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(run())
    assert waits == [7, 7, 7]
