"""The login limit holds against headers the caller chooses (audit H-1).

Runs a real uvicorn with the flags the Dockerfile starts it with: the fault was in those flags.
"""
import asyncio
import os
import shlex
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet

from app.api.common import FailedLogins

ROOT = Path(__file__).parents[1]
PASSWORD = "desk-password-123"


@contextmanager
def server(url, **env):
    command = (ROOT / "Dockerfile").read_text().split("exec .venv/bin/uvicorn ")[1].split('"]')[0]
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    args = command.replace("${PORT:-10000}", str(port)).replace("0.0.0.0", "127.0.0.1")
    args = shlex.split(args)  # as the shell in CMD does, so quotes are not passed on
    values = {"PATH": os.environ["PATH"], "DATABASE_URL": url, "LLM_API_KEY": "fake-llm-key-for-tests",
              "ENCRYPTION_KEY": Fernet.generate_key().decode(), "PII_PEPPER": "fake-pepper-for-tests",
              "DESK_CONTACT": "the Dellivery help desk", "DESK_PASSWORD": PASSWORD, "TMS_API_KEY": "fake-tms-key-for-tests",
              "COOKIE_SECRET": "cookie-secret-for-tests"} | env
    process = subprocess.Popen([sys.executable, "-m", "uvicorn", *args], cwd=ROOT, env=values,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
            for _ in range(100):
                try:
                    client.get("/ping")
                    break
                except httpx.TransportError:
                    time.sleep(0.1)
            yield client
    finally:
        process.kill()
        process.wait()


def guess(client, headers, password="wrong"):
    return client.post("/api/desk/login", json={"operator": "Asha", "password": password}, headers=headers)


def forged(name, turn):
    return {name: f"203.0.113.{turn}"}


@pytest.mark.parametrize("env, header", [({}, "X-Forwarded-For"), ({}, "CF-Connecting-IP"),
                                         ({"RENDER": "true"}, "X-Forwarded-For"),
                                         ({"RENDER": "true"}, "True-Client-IP")])
def test_a_forged_header_does_not_reset_the_login_limit(empty_database, env, header):
    with server(empty_database, **env) as client:
        answers = [guess(client, forged(header, turn)).status_code for turn in range(11)]
        assert answers == [401] * 10 + [429]


def test_on_render_the_address_is_the_one_cloudflare_states(empty_database):
    with server(empty_database, RENDER="true") as client:
        for turn in range(11):  # eleven callers, one guess each
            assert guess(client, forged("CF-Connecting-IP", turn)).status_code == 401
        good = guess(client, forged("CF-Connecting-IP", 50), PASSWORD)
        assert good.status_code == 200 and "Secure" in good.headers["set-cookie"]


def test_many_failures_from_anywhere_slow_everyone_down_but_lock_nobody_out():
    async def scenario():
        now, waited = [0.0], []

        async def sleep(seconds):
            waited.append(seconds)

        logins = FailedLogins(clock=lambda: now[0], sleep=sleep)
        for _ in range(logins.free):
            assert await logins.turn() and not waited
        answers = [await logins.turn() for _ in range(30)]  # all at once, from any number of addresses
        assert answers.count(True) < 15 and max(waited) <= logins.longest_wait
        now[0] += 60  # the flood pauses: the operator waits no time at all, and gets in
        waited.clear()
        assert await logins.turn() and not waited
        logins.succeeded()
        now[0] += logins.window  # and the slowness ends by itself
        for _ in range(logins.free):
            assert await logins.turn() and not waited

    asyncio.run(scenario())
