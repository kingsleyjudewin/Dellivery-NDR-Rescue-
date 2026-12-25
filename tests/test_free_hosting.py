"""What a free web service and a free, sleeping database need."""
import asyncio

import psycopg
import pytest
import yaml

from app.config import load_settings
from app.db import open_pool
from tests.desk_world import desk_world


def test_the_pool_recovers_from_dropped_connections(empty_database):
    async def go():
        pool = await open_pool(empty_database)
        try:
            async with pool.connection() as conn:
                pid = (await (await conn.execute("SELECT pg_backend_pid()")).fetchone())[0]
            with psycopg.connect(empty_database, autocommit=True) as other:
                other.execute("SELECT pg_terminate_backend(%s)", (pid,))
            async with pool.connection() as conn:
                assert (await (await conn.execute("SELECT 1")).fetchone())[0] == 1
        finally:
            await pool.close()

    asyncio.run(go())


def test_ping_needs_no_database(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        def no_database(*_args, **_kwargs):
            raise AssertionError("ping used the database")

        monkeypatch.setattr(w.client.app.state.pool, "connection", no_database)
        assert w.client.get("/ping").json() == {"ok": True} and w.client.head("/ping").status_code == 200


def test_the_pooled_connection_string_is_refused():
    env = {name: "x" for name in ("LLM_API_KEY", "ENCRYPTION_KEY", "PII_PEPPER", "DESK_CONTACT")}
    with pytest.raises(RuntimeError, match="direct"):
        load_settings(env | {"DATABASE_URL": "postgresql://u:p@ep-x-pooler.ap-southeast-1.aws.neon.tech/db"})


def test_render_has_no_paid_plan_and_no_database():
    with open("render.yaml") as f:
        spec = yaml.safe_load(f)
    assert "databases" not in spec and [s["plan"] for s in spec["services"]] == ["free"]
