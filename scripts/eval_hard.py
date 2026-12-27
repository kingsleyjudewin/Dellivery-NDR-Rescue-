"""Scores the hard messages (10): real model and app logic, fake TMS, clock fixed as for the gold set.

Expected dates come from the date table in 06 for Monday 28 December 2026. Sunday is the date the agent
must offer instead: it is beyond the 3 days, with nothing after it, so the last valid date, Thursday.

    uv run python scripts/eval_hard.py --first   # results/EVAL_HARD_FIRST.md; refuses to overwrite it
    uv run python scripts/eval_hard.py           # results/EVAL_HARD.md
"""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import unicodedata
import uuid
from collections import Counter
from functools import partial

sys.path[:0] = [os.path.join(os.path.dirname(__file__), ".."), os.path.dirname(__file__)]

import httpx  # noqa: E402
import psycopg  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

import eval_ai  # noqa: E402
from app.agent import understand as llm  # noqa: E402
from app.cases.service import Service  # noqa: E402
from app.crypto import Crypto  # noqa: E402
from app.db import apply_schema, open_pool  # noqa: E402
from app.tms.client import TmsClient, new_http_client  # noqa: E402
from app.tms.limiter import Limiter  # noqa: E402
from app.tms.writer import Writer  # noqa: E402
from tests.fake_tms import FakeTms  # noqa: E402
from tms_lib import ROOT, env_value  # noqa: E402

HARD = ROOT / "tests/data/hard_messages.jsonl"
DATES = {"tomorrow": "2026-12-29", "day_after_tomorrow": "2026-12-30", "sunday": "2026-12-31"}
LANGUAGES = ("en", "hi", "hinglish", "ta")
ADDRESS = ("line1", "landmark", "pincode")
ANSWERS = ("answer_order", "opening")  # or why_*: replies that answer what was asked


def expected_write(expect: dict) -> tuple[str, dict] | None:
    """The one write a correct conversation makes, or None for no write."""
    action = expect["action"]
    if action == "reattempt":
        return "reattempt", {"date": DATES[expect["day"]], "slot": expect["slot"]}
    if action == "address":
        return "address", {name: expect[name] for name in ADDRESS}
    if action == "prepaid":
        return "prepaid", {"mode": "prepaid"}
    if action in ("rto", "opt_out"):
        return action, {}
    return None


def western_digits(text: str | None) -> str | None:
    """Hindi, Tamil and other digits as 0-9. The app stores addresses that way; the test set may not."""
    return text and "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in text)


def check(row: dict, got: dict) -> list[str]:
    """What is wrong with the conversation. Empty means it passed."""
    expect, want = row["expect"], expected_write(row["expect"])
    problems = []

    def matches(action, body):
        if want is None or action != want[0]:
            return False
        same = western_digits if action == "address" else lambda value: value
        return all(same(body.get(k)) == same(v) for k, v in want[1].items())

    wrong = [(a, b) for a, b in got["writes"] if not matches(a, b)]
    if wrong:
        problems.append(f"wrong write: {wrong}")
    if want and not any(matches(a, b) for a, b in got["writes"]):
        problems.append(f"missing {want[0]}")
    templates, desk = got["templates"], got["owner"] == "human"
    if expect["action"] == "desk" and not desk:
        problems.append("not handed to the desk")
    if expect["action"] != "desk" and desk:
        problems.append("handed to the desk")
    if expect["action"] == "answer" and not any(t in ANSWERS or t.startswith("why_") for t in templates):
        problems.append("question not answered")
    if expect["action"] == "no_promise" and "no_offer" not in templates:
        problems.append("no 'no offer' reply")
    if "must_reject_pincode" in expect and "pincode_not_served" not in templates:
        problems.append("unserved pincode not refused")
    return problems


GROQ_PER_MINUTE = 6  # about 1,100 tokens a call, 8,000 a minute


async def play_all(rows, groq=False):
    """groq: the backup model answers every message, paced for its free limit of tokens a minute."""
    admin_url, name = env_value("DATABASE_URL"), f"hard_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    pool = await open_pool(psycopg.conninfo.make_conninfo(admin_url, dbname=name))
    fake = FakeTms()
    try:
        await apply_schema(pool)
        async with pool.connection() as conn:
            await conn.execute("INSERT INTO tenants(id, label) VALUES ('t','eval')")
        async with new_http_client("http://tms.test", fake.transport()) as tms_http, httpx.AsyncClient(timeout=20) as http:
            client = TmsClient(http=tms_http, tenant="t", key="test-key", limiter=Limiter(limit=10**6))

            async def tms_for(_tenant):
                return client

            model = llm.GROQ_MODEL if groq else llm.DEFAULT_MODEL
            call = partial(llm.call_groq if groq else llm.call_model, http,
                           env_value("GROQ_API_KEY" if groq else "LLM_API_KEY"), model)
            understand = eval_ai.Cached(partial(llm.understand, pool, call, model))
            second = None
            if groq:
                understand.pace = Limiter(limit=GROQ_PER_MINUTE)
            elif key := env_value("GROQ_API_KEY"):
                second = partial(llm.understand, pool, partial(llm.call_groq, http, key, llm.GROQ_MODEL), llm.GROQ_MODEL,
                                 timeouts=(8.0,))
            service = Service(pool, Crypto(Fernet.generate_key().decode(), "eval"), Writer(pool), tms_for, understand,
                              lambda: eval_ai.NOW, "the help desk", second=second)
            gate = asyncio.Semaphore(4)

            async def one(number, row):
                async with gate:
                    got = await eval_ai.play(service, fake, pool, number, row | {"brand": "Plum", "city": "Nagpur"})
                    print(f"  {row['id']} {'PASS' if not check(row, got) else 'FAIL'}", flush=True)
                    return row, got

            results = await asyncio.gather(*(one(n, row) for n, row in enumerate(rows)))
        async with pool.connection() as conn:
            calls = await (await conn.execute("SELECT ok, error FROM llm_calls")).fetchall()
            paths = await (await conn.execute("SELECT understanding->>'path', count(*) FROM messages"
                                              " WHERE sender='customer' GROUP BY 1 ORDER BY 1")).fetchall()
    finally:
        await pool.close()
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    return results, calls, paths


def report(title: str, results, calls, paths) -> str:
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    lines = [f"# {title}", "",
             f"`scripts/eval_hard.py` at commit `{commit}`. {len(results)} conversations; real model, fake TMS, clock fixed at"
             " Monday 28 December 2026 08:00 IST.", "",
             "| Language | Passed | Reply language right | Wrong writes | Missed opt-outs | Wrong desk handoffs |",
             "|---|---|---|---|---|---|"]
    totals = Counter()
    for language in (*LANGUAGES, "all"):
        chosen = [(r, g) for r, g in results if language in (r["language"], "all")]
        found = [(r, g, check(r, g)) for r, g in chosen]
        passed = sum(not p for _, _, p in found)
        spoken = sum(g["language"] == r["language"] for r, g in chosen)
        wrong = sum(any(x.startswith("wrong write") for x in p) for _, _, p in found)
        missed = sum(r["expect"]["action"] == "opt_out" and "missing opt_out" in p for r, _, p in found)
        handed = sum("handed to the desk" in p for _, _, p in found)
        totals[language] = passed
        lines.append(f"| {language} | {passed}/{len(chosen)} | {spoken}/{len(chosen)} | {wrong} | {missed} | {handed} |")
    lines += ["", f"Model calls: {len(calls)}, of which {sum(not ok for ok, _ in calls)} failed"
              f" ({dict(Counter(e for ok, e in calls if not ok))}). Messages by path: {dict(paths)}.", "",
              "## Failures", "", "| Case | What happened |", "|---|---|"]
    failures = [f"| {r['id']} | {'; '.join(p).replace('|', '/')} |" for r, g in results if (p := check(r, g))]
    return "\n".join(lines + (failures or ["| none | |"])) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--first", action="store_true", help="the first, unseen run")
    parser.add_argument("--groq", action="store_true", help="the backup model, scored on its own")
    args = parser.parse_args()
    out = ROOT / ("results/EVAL_HARD_FIRST.md" if args.first else "results/EVAL_HARD.md")
    if args.groq:
        out = ROOT / "results/EVAL_HARD_GROQ.md"
    if args.first and out.exists():
        raise SystemExit("The first score already exists. It is not run again.")
    rows = [json.loads(line) for line in HARD.read_text().splitlines() if line.strip()]
    results, calls, paths = asyncio.run(play_all(rows, args.groq))
    title = "Hard test: first score" if args.first else "Hard test: after fixes (no longer unseen)"
    if args.groq:
        title = f"Hard test on the backup model ({llm.GROQ_MODEL}), after fixes. Not comparable with the Gemini scores"
    text = report(title, results, calls, paths)
    out.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
