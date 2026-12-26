import asyncio
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import logs
from app.config import load_settings
from app.db import apply_schema, open_pool
from app.main import app

CHECK_SCHEMA = Path(__file__).parents[1] / "docs/architecture/checks/check_schema.py"
SETTINGS = {"DATABASE_URL": "postgresql://x", "LLM_API_KEY": "k", "ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "PII_PEPPER": "p", "DESK_CONTACT": "the help desk"}


@pytest.mark.parametrize("env", [{}, {"DATABASE_URL": "  "}])
def test_refuses_to_start_without_the_database_url(env):
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        load_settings(env)


@pytest.mark.parametrize("name", sorted(SETTINGS))
def test_refuses_to_start_without_each_secret_and_never_prints_them(name):
    with pytest.raises(RuntimeError, match=name):
        load_settings({k: v for k, v in SETTINGS.items() if k != name})
    assert SETTINGS["ENCRYPTION_KEY"] not in repr(load_settings(SETTINGS))


def test_app_does_not_start_without_settings(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        with TestClient(app):
            pass


def test_schema_is_applied_once_even_when_two_instances_start(empty_database):
    async def start_twice():
        pools = [await open_pool(empty_database), await open_pool(empty_database)]
        await asyncio.gather(*(apply_schema(pool) for pool in pools))
        await apply_schema(pools[0])  # a later restart
        for pool in pools:
            await pool.close()

    asyncio.run(start_twice())
    with psycopg.connect(empty_database) as conn:
        tables = conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'").fetchone()[0]
    assert tables == 8


def test_healthz_is_200_with_a_database_and_503_without(empty_database, monkeypatch):
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DATABASE_URL", empty_database)
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc1234def")  # set by the host: which commit is live
    with TestClient(app) as client:
        response = client.get("/healthz")
        assert (response.status_code, response.json()) == (200, {"ok": True, "worker_last_run": None, "commit": "abc1234def"})
        client.portal.call(app.state.pool.close)
        down = client.get("/healthz")
        assert down.status_code == 503 and down.json()["error"]["code"] == "database_unavailable"


def test_check_schema_passes_on_an_empty_database(empty_database):
    result = subprocess.run([sys.executable, str(CHECK_SCHEMA), empty_database], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def test_chat_link_tokens_are_not_logged(monkeypatch):
    monkeypatch.setattr(logs, "_secrets", set())  # other tests register one-letter fake keys
    for path in ("/c/6162.deadbeef", "/api/chat/6162.deadbeef"):
        line = logs.redact(f'127.0.0.1 - "GET {path} HTTP/1.1" 200')
        assert "deadbeef" not in line and "[token]" in line and line.endswith('HTTP/1.1" 200')
    assert logs.redact("GET /desk/cases/abc") == "GET /desk/cases/abc"

