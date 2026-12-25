"""Demo data: 30 pilot conversations through the real app, the live TMS sandbox and the real model.

NDRs are the sandbox's seeded copy of the pilot NDR file; customer messages are the pilot conversations,
unchanged. It writes to those seeded NDRs, so it uses a sandbox tenant of its own (TMS_SANDBOX_5) and a
database of its own (dellivery_demo). Every case is marked as test data.

    uv run python scripts/seed_demo.py            # create the data (about 10 minutes, free model quota)
    uv run python scripts/seed_demo.py --serve    # open the console on it, at http://127.0.0.1:8000/desk
"""
import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from collections import defaultdict
from datetime import timedelta

sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]

import psycopg  # noqa: E402
import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tms_lib import ROOT, Sandbox, env_value, tenant_key  # noqa: E402

DATABASE = "dellivery_demo"
CONVERSATIONS = ROOT / "Pilot pack/sample_conversations.jsonl"
SECONDS_BETWEEN_MESSAGES = 5  # the free model tier allows 15 requests a minute
# How many conversations of each kind, by the pilot pack's own label.
WANTED = {"reattempt": 6, "address_update": 5, "prepaid": 4, "rto": 3, "no_reply": 3, "opt_out": 3,
          "close_politely": 2, "redirect": 2, "no_promise": 2}


def settings_for_demo() -> str:
    """Point the app at the demo tenant and database. Returns the tenant's key."""
    env_file = ROOT / ".env"
    for name in ("DESK_PASSWORD", "COOKIE_SECRET"):
        if not env_value(name):
            with env_file.open("a") as env:
                env.write(f"{name}={secrets.token_urlsafe(18)}\n")
    for line in env_file.read_text().splitlines():
        if "=" in line and not line.startswith("#"):
            name, value = line.split("=", 1)
            os.environ.setdefault(name.strip(), value.strip().strip('"'))
    key = tenant_key("TMS_SANDBOX_5")
    admin = env_value("DATABASE_URL")
    with psycopg.connect(admin, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            conn.execute(f"CREATE DATABASE {DATABASE}")
    os.environ.update(DATABASE_URL=psycopg.conninfo.make_conninfo(admin, dbname=DATABASE), TMS_API_KEY=key,
                      WORKER_ENABLED="false", EVAL_ENDPOINTS_ENABLED="false")
    return key


def open_ndrs(key: str) -> list[dict]:
    box, page, found = Sandbox(key), 1, []
    while page:
        answer = box.retrying("GET", f"/v1/ndr?status=open&page={page}&per_page=50")
        if answer["status"] != 200:
            raise SystemExit(f"Could not read the NDR list: {answer['status']}")
        found += answer["response"]["data"]
        page = answer["response"].get("next_page")
    return found


def choose(ndrs: list[dict]) -> list[tuple[dict, dict]]:
    """Pair each chosen conversation with a seeded NDR of the same reason, brand, city and language."""
    by_kind = defaultdict(list)
    for line in CONVERSATIONS.read_text().splitlines():
        row = json.loads(line)
        by_kind[row["gold"]["action"]].append(row)
    free = defaultdict(list)
    for ndr in ndrs:
        free[(ndr["reason_code"], ndr["brand"], ndr["address"]["city"])].append(ndr)
    pairs, per_language = [], defaultdict(int)
    for kind, count in WANTED.items():
        rows = by_kind[kind]
        if kind == "address_update":  # include one conversation with a pincode that must be refused
            rows = sorted(rows, key=lambda r: not r["gold"].get("must_reject_pincode"))[:1] + rows
        picked = 0
        while picked < count:
            candidates = [r for r in rows if free[(r["reason_code"], r["brand"], r["city"])]]
            if not candidates:
                break
            row = min(candidates, key=lambda r: per_language[r["language"]])  # spread the four languages
            rows = [r for r in rows if r["conversation_id"] != row["conversation_id"]]
            pool = free[(row["reason_code"], row["brand"], row["city"])]
            same = [n for n in pool if n["customer"].get("preferred_language") in (row["language"], None)]
            ndr = (same or pool)[0]
            pool.remove(ndr)
            pairs.append((row, ndr))
            per_language[row["language"]] += 1
            picked += 1
    return pairs


def seed(client: TestClient, pairs) -> None:
    from app.cases import store
    from app.worker import Worker

    app, portal = client.app, client.portal
    state = app.state
    service, desk = state.service, state.desk

    async def open_case(ndr):
        await service.contact(desk.tenant, ndr)
        async with state.pool.connection() as conn:
            row = await (await conn.execute("SELECT id FROM cases WHERE tenant_id=%s AND ndr_id=%s",
                                            (desk.tenant, ndr["ndr_id"]))).fetchone()
            await store.record(conn, row[0], "test_data", {"conversation": "pilot pack"})
        return str(row[0])

    client.post("/api/desk/login", json={"operator": "Test operator", "password": state.settings.desk_password})
    for number, (row, ndr) in enumerate(pairs, 1):
        case = portal.call(open_case, ndr)
        link = "/api/chat/" + client.get(f"/api/desk/cases/{case}").json()["chat_path"].split("/")[-1]
        for turn, text in enumerate(row["customer_turns"]):
            time.sleep(SECONDS_BETWEEN_MESSAGES)
            response = client.post(link, json={"text": text, "client_id": f"seed-{turn}"})
            if response.status_code != 200:
                print(f"  message failed: {response.status_code} {response.json()['error']['code']}")
        print(f"  {number}/{len(pairs)} {ndr['awb']} {row['gold']['action']} ({row['language']})", flush=True)

    worker = Worker(service, state.settings, desk.tenant, service.now)

    async def settle():  # writes the TMS did not answer in time
        await worker.retry_writes()
        await worker.settle_cases()

    for _ in range(3):
        time.sleep(30)
        portal.call(settle)
    desk_examples(client)


def desk_examples(client: TestClient) -> None:
    """The pilot file has no conversation that needs a person. So the worker's clock is moved forward: the
    customers who never replied get the reminder, then reach the desk. One of them is then closed from the desk."""
    from app.worker import Worker

    state = client.app.state
    for minutes in (46, 92):
        later = timedelta(minutes=minutes)
        worker = Worker(state.service, state.settings, state.desk.tenant, lambda: state.service.now() + later)
        silent_only = """UPDATE cases c SET next_action_at=NULL WHERE next_action_at IS NOT NULL AND EXISTS
            (SELECT 1 FROM messages m WHERE m.case_id=c.id AND m.sender='customer')"""

        async def timers(worker=worker):
            async with state.pool.connection() as conn:
                await conn.execute(silent_only)
            await worker.timers()

        client.portal.call(timers)
    client.post("/api/desk/login", json={"operator": "Test operator", "password": state.settings.desk_password})
    waiting = client.get("/api/desk/cases", params={"view": "needs_you"}).json()["cases"]
    if len(waiting) > 1:
        case = waiting[-1]["id"]
        client.post(f"/api/desk/cases/{case}/takeover")
        client.post(f"/api/desk/cases/{case}/messages", json={"text": "Test message from the desk."})
        client.post(f"/api/desk/cases/{case}/close", json={"note": "Test data: closed by the seed script."})


def summary(url: str) -> None:
    queries = {
        "cases by outcome": "SELECT coalesce(outcome, 'open: ' || stage || '/' || owner), count(*) FROM cases GROUP BY 1 ORDER BY 1",
        "cases by language": "SELECT language, count(*) FROM cases GROUP BY 1 ORDER BY 1",
        "desk reasons": "SELECT handoff_reason, count(*) FROM cases WHERE handoff_reason IS NOT NULL GROUP BY 1 ORDER BY 1",
        "writes": "SELECT action || ' ' || status, count(*) FROM tms_writes GROUP BY 1 ORDER BY 1",
        "model calls ok": "SELECT ok::text, count(*) FROM llm_calls GROUP BY 1",
    }
    with psycopg.connect(url) as conn:
        for name, sql in queries.items():
            print(f"{name}: " + ", ".join(f"{a} {b}" for a, b in conn.execute(sql).fetchall()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--serve", action="store_true", help="run the console on the demo data")
    args = parser.parse_args()
    key = settings_for_demo()
    from app.main import app  # reads the settings chosen above

    if args.serve:
        print("Sign in with any name and the DESK_PASSWORD line of .env")
        uvicorn.run(app, host="127.0.0.1", port=8000)
        return
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        if conn.execute("SELECT to_regclass('cases')").fetchone()[0] and conn.execute("SELECT count(*) FROM cases").fetchone()[0]:
            raise SystemExit(f"{DATABASE} already has cases. Drop that database to seed again.")
    print("Reading the sandbox's NDRs (about 2 minutes)")
    ndrs = open_ndrs(key)
    pairs = choose(ndrs)
    print(f"{len(ndrs)} open NDRs; {len(pairs)} conversations chosen")
    time.sleep(60)  # let the TMS per-minute allowance recover before the app uses it
    with TestClient(app) as client:
        seed(client, pairs)
    summary(os.environ["DATABASE_URL"])


if __name__ == "__main__":
    main()
