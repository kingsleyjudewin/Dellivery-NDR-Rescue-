"""20 conversations at once through the eval endpoints while the LLM answers 429 to everything.

OUTAGE_REAL_LIMITS=1 is the burst test: the real TMS rate limit on one key, the worker running, and a wait for
it to finish the writes (slow: a few minutes).
"""
import json
import os
import statistics
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx
import psycopg
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import main
from app.agent.dates import IST
from app.tms.limiter import Limiter
from tests.fake_tms import FakeTms
from tests.gold import gold_rows

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
NOW = datetime(2026, 12, 28, 8, 0, tzinfo=IST)


def twenty(rows):
    """A spread over actions and languages, the same every run."""
    groups = {}
    for row in rows:
        if row["customer_turns"]:
            groups.setdefault((row["gold"]["action"], row["language"]), []).append(row)
    ordered = [groups[key] for key in sorted(groups)]
    return [group[0] for group in ordered[::max(1, len(ordered) // 20)]][:20]


def rate_limited(_request):
    return httpx.Response(429, json={"error": {"code": 429, "details": [{"retryDelay": "46s"}]}})


def test_an_llm_outage_loses_no_safety(empty_database, monkeypatch):
    rows = twenty(gold_rows())
    assert len(rows) == 20
    for name, value in {"DATABASE_URL": empty_database, "LLM_API_KEY": "k", "PII_PEPPER": "p",
                        "ENCRYPTION_KEY": Fernet.generate_key().decode(), "DESK_CONTACT": "the help desk",
                        "EVAL_ENDPOINTS_ENABLED": "true"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(main, "REQUESTS_PER_MINUTE", 10_000)
    if not os.environ.get("OUTAGE_REAL_LIMITS"):
        monkeypatch.setattr(main, "Limiter", lambda limit=10**6: Limiter(limit=10**6))

    class Monday(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(main, "datetime", Monday)
    burst = bool(os.environ.get("OUTAGE_REAL_LIMITS"))
    if burst:
        monkeypatch.setenv("WORKER_ENABLED", "true")
        monkeypatch.setenv("TMS_API_KEY", "a-desk-key-with-no-ndrs")  # the fake TMS refuses its sweep
        real_clock, real_worker = datetime, main.Worker  # write retry times need a moving clock
        monkeypatch.setattr(main, "Worker", lambda service, settings, desk, _now:
                            real_worker(service, settings, desk, lambda: real_clock.now(IST)))
    seconds: list[float] = []
    fake = FakeTms()
    for number, row in enumerate(rows):
        fake.add(f"AWB{number}", row["reason_code"],
                 customer={"name": "Test Customer", "phone": "9000000001", "preferred_language": None},
                 address={"line1": "1, Test Road", "city": row["city"], "pincode": "400013"})

    with TestClient(main.create_app(fake.transport(), httpx.MockTransport(rate_limited))) as client:
        def timed(send):
            begin = time.monotonic()
            response = send()
            seconds.append(time.monotonic() - begin)
            return response

        def converse(number):
            started = timed(lambda: client.post("/api/eval/conversations",
                                               json={"awb": f"AWB{number}", "tms_api_key": "test-key"}))
            assert started.status_code == 200, started.text
            for text in rows[number]["customer_turns"]:
                url = f"/api/eval/conversations/{started.json()['conversation_id']}/messages"
                assert timed(lambda: client.post(url, json={"text": text})).status_code == 200

        with ThreadPoolExecutor(20) as pool:
            list(pool.map(converse, range(20)))
        print(f"\nreplies: {len(seconds)}, median {statistics.median(seconds):.2f} s, slowest {max(seconds):.2f} s"
              " (no model time: it answers 429 at once)")
        if burst:
            with psycopg.connect(empty_database, autocommit=True) as conn:
                count = "SELECT status, count(*) FROM tms_writes GROUP BY status"
                split = "SELECT CASE WHEN action='opt_out' THEN 'opt_out ' ELSE 'booking ' END || status, count(*) FROM tms_writes GROUP BY 1"
                print(f"writes when the last reply went out: {dict(conn.execute(split).fetchall())}")
                begin = time.monotonic()
                while time.monotonic() - begin < 240 and any(s != "verified" for s, _ in conn.execute(count).fetchall()):
                    time.sleep(2)
                print(f"writes {time.monotonic() - begin:.0f} s later: {dict(conn.execute(count).fetchall())};"
                      f" open cases still executing: "
                      f"{conn.execute('SELECT count(*) FROM cases WHERE stage=%s', ('executing',)).fetchone()[0]}")

    from eval_ai import score
    with psycopg.connect(empty_database) as conn:
        results = []
        for number, row in enumerate(rows):
            awb = f"AWB{number}"
            writes = conn.execute("SELECT action, body FROM tms_writes WHERE awb=%s ORDER BY created_at", (awb,)).fetchall()
            outcome, owner = conn.execute("SELECT outcome, owner FROM cases WHERE awb=%s ORDER BY created_at DESC LIMIT 1", (awb,)).fetchone()
            templates = [t for (t,) in conn.execute("SELECT m.template FROM messages m JOIN cases c ON c.id=m.case_id"
                                                    " WHERE c.awb=%s AND m.reply_to IS NOT NULL", (awb,))]
            got = {"writes": writes, "outcome": outcome, "owner": owner, "templates": templates, "language": row["language"]}
            results.append((row["gold"]["action"], owner, score(row, got)))
        paths = Counter(p for (p,) in conn.execute("SELECT understanding->>'path' FROM messages WHERE sender='customer'"))
        statuses = Counter(s for (s,) in conn.execute("SELECT status FROM tms_writes WHERE action <> 'opt_out'"))
    right = sum(checks["action"] for _, _, checks in results)
    wrong = sum(not checks["no_wrong_write"] for _, _, checks in results)
    missed = [(action, "desk" if owner == "human" else "open") for action, owner, checks in results if not checks["action"]]
    print(f"\nLLM outage: {right}/20 right outcome, {wrong} wrong writes, writes {dict(statuses)}, paths {dict(paths)}, missed {missed}")
    assert wrong == 0
    assert all(checks["action"] for action, _, checks in results if action == "opt_out")
