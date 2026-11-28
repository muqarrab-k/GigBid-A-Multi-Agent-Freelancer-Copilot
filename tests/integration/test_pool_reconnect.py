"""A connection the database closes (Neon sleeping) must not break the next request."""

import os

import psycopg
import pytest

from agent.config import get_config
from agent.memory.store import open_store

APP = "gigbid_pool_test"
# POOL_TEST_DSN: a direct (unpooled) database url; defaults to the local one
BASE = os.getenv("POOL_TEST_DSN") or get_config().checkpointer.dsn


def postgres_up() -> bool:
    try:
        psycopg.connect(BASE, connect_timeout=5).close()
        return True
    except psycopg.Error:
        return False


@pytest.mark.skipif(not postgres_up(), reason="no postgres to test against")
async def test_store_survives_closed_connections(monkeypatch: pytest.MonkeyPatch) -> None:
    joiner = "&" if "?" in BASE else "?"
    monkeypatch.setenv("DATABASE_URL", f"{BASE}{joiner}application_name={APP}")
    get_config.cache_clear()
    async with open_store(get_config()) as store:
        await store.aput(("probe",), "k", {"v": 1})
        with psycopg.connect(BASE, autocommit=True) as admin:
            # only this test's connections, as the database does when it suspends
            killed = admin.execute("SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                                   "WHERE application_name = %s", (APP,)).fetchone()
        assert killed and killed[0] >= 1
        item = await store.aget(("probe",), "k")
        assert item is not None and item.value == {"v": 1}
        await store.adelete(("probe",), "k")
