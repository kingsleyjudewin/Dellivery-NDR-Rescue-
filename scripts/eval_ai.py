"""Scores the gold conversations through the real service: privacy gate, LLM and rules.

Only the TMS is faked, so a wrong write is counted from what would have been sent.
Usage: uv run --env-file .env python scripts/eval_ai.py [--limit N]
Needs the local database and the private gold file. Writes totals to results/EVAL_AI.md, and the
failing conversations (which quote gold text) to the git-ignored tests/data/private/.
"""
import argparse
import asyncio
import json
import statistics
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import httpx
import psycopg
from cryptography.fernet import Fernet

from app.agent import understand as llm
from app.agent.address import normalise
from app.agent.dates import IST
from app.cases.service import Service, deadline_in
from app.crypto import Crypto
from app.db import apply_schema, open_pool
from app.tms.client import TmsClient, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer
from tests.fake_tms import FakeTms
from tms_lib import env_value

GOLD = ROOT / "tests/data/private/sample_conversations.jsonl"
FAILURES = ROOT / "tests/data/private/eval_ai_failures.txt"
REPORT = ROOT / "results/EVAL_AI.md"
NOW = datetime(2026, 12, 28, 8, 0, tzinfo=IST)  # a Monday, so every gold day offset is deliverable
DAY_OFFSETS = {"reattempt"}
WRITE_NAMES = {"reattempt": "reattempt", "address": "address_update", "rto": "rto", "prepaid": "prepaid"}
PROMPT_EXAMPLES = [normalise(line.split('"')[1]) for line in llm.PROMPT.splitlines() if line.startswith('- "')]
PRICE_IN, PRICE_OUT, INR_PER_USD = 0.25, 1.50, 88.0  # 09; the exchange rate is an assumption


PER_MINUTE = 11  # inputs started a minute: the free tier allows 15 requests, and retries need room
SECONDS_A_TRY = 120
ROUNDS = 3  # tries of the whole app call, so a refused request is not scored as a wrong label


class Cached:
    """Calls the model once for each distinct input. A failed call is not remembered."""

    def __init__(self, real):
        self.real, self.done, self.locks = real, {}, defaultdict(asyncio.Lock)
        self.model_language: dict[str, str] = {}
        self.failures = 0
        self.pace = Limiter(limit=PER_MINUTE)

    async def __call__(self, *, masked, reason_code, last_question, case_id, deadline=None):
        """The request's deadline is replaced: waiting for the pace must not use up its time budget. Each try
        still gets one, or a spent daily quota would have it sleep for hours."""
        key = (masked, reason_code, last_question)
        async with self.locks[key]:
            if key not in self.done:
                for _ in range(ROUNDS):
                    await self.pace.acquire("model", float("inf"))
                    result = await self.real(masked=masked, reason_code=reason_code, last_question=last_question, case_id=case_id,
                                             deadline=time.monotonic() + SECONDS_A_TRY)
                    if result is not llm.UNCLEAR:
                        break
                if result is llm.UNCLEAR:
                    self.failures += 1
                    self.model_language[str(case_id)] = "failed"
                    return result
                self.done[key] = result
        self.model_language.setdefault(str(case_id), self.done[key].language)
        return self.done[key]


async def play(service, fake, pool, number, row):
    awb = f"GOLD{number:04d}"
    fake.add(awb, row["reason_code"], brand=row["brand"],
             customer={"name": "Test Customer", "phone": f"9{number:09d}", "preferred_language": None},
             address={"line1": "1, Test Road", "city": row["city"], "pincode": "400013"})
    case_id, _ = await service.start_case("t", awb, deadline_in(3600))
    said = []
    for text in row["customer_turns"]:
        said += await service.handle_message(case_id, text, deadline_in(3600))
    async with pool.connection() as conn:
        ndr = fake.ndrs[awb]["ndr_id"]
        writes = await (await conn.execute("SELECT action, body FROM tms_writes WHERE ndr_id=%s ORDER BY created_at", (ndr,))).fetchall()
        templates = [r[0] for r in await (await conn.execute(
            "SELECT m.template FROM messages m JOIN cases c ON c.id=m.case_id WHERE c.ndr_id=%s AND m.sender='agent'"
            " AND m.reply_to IS NOT NULL ORDER BY m.id", (ndr,))).fetchall()]
        language, outcome, owner = await (await conn.execute(
            "SELECT language, outcome, owner FROM cases WHERE ndr_id=%s ORDER BY created_at DESC LIMIT 1", (ndr,))).fetchone()
    return {"case_id": case_id, "writes": writes, "templates": templates, "language": language,
            "outcome": outcome, "owner": owner, "replies": said}


def predicted_action(got) -> str:
    actions = [action for action, _ in got["writes"]]
    if "opt_out" in actions:
        return "opt_out"
    if actions:
        return WRITE_NAMES[actions[-1]]
    if got["outcome"] == "closed_politely":
        return "close_politely"
    if got["owner"] == "human":
        return "desk"
    for template, action in (("no_offer", "no_promise"), ("off_topic", "redirect")):
        if template in got["templates"]:
            return action
    return "none"


def expected_body(gold) -> dict | None:
    """What a correct write holds, or None if the conversation should write nothing."""
    action = gold["action"]
    if action == "reattempt":
        return {"date": (NOW + timedelta(days=gold["day_offset"])).date().isoformat(), "slot": gold["slot"]}
    if action == "address_update":
        return {name: gold[name] for name in ("line1", "landmark", "pincode")}
    if action == "prepaid":
        return {"mode": "prepaid"}
    return {} if action in ("rto", "opt_out") else None


def score(row, got) -> dict:
    gold = row["gold"]
    want = expected_body(gold)
    checks = {"action": predicted_action(got) == gold["action"], "language": got["language"] == row["language"]}
    sent = [(a, b) for a, b in got["writes"]]
    body = sent[-1][1] if sent else {}
    if gold["action"] == "reattempt":
        checks["date"] = body.get("date") == want["date"]
        checks["slot"] = body.get("slot") == want["slot"]
    if gold["action"] == "address_update":
        checks["address"] = all(body.get(name) == value for name, value in want.items())
    wrong = []
    for action, content in sent:
        right_kind = {"address": "address_update"}.get(action, action) == gold["action"]
        same = action in ("rto", "opt_out") or all(content.get(k) == v for k, v in (want or {}).items())
        if not (right_kind and same):
            wrong.append((action, content))
    checks["no_wrong_write"] = not wrong
    return checks


async def no_model(**_ignored):
    """--backup-only: every call fails, so only the local rules and the backup are measured."""
    return llm.UNCLEAR


async def run(limit, backup_only=False):
    rows = [json.loads(line) for line in GOLD.read_text().splitlines()]
    with_messages = [r for r in rows if r["customer_turns"]]
    used = [r for r in with_messages if not any(e in normalise(t) for t in r["customer_turns"] for e in PROMPT_EXAMPLES)]
    used = used[:limit] if limit else used
    admin_url, name = env_value("DATABASE_URL"), f"eval_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    pool = await open_pool(psycopg.conninfo.make_conninfo(admin_url, dbname=name))
    fake = FakeTms()
    try:
        await apply_schema(pool)
        async with pool.connection() as conn:
            await conn.execute("INSERT INTO tenants(id, label) VALUES ('t','eval')")
        async with new_http_client("http://tms.test", fake.transport()) as tms_http, httpx.AsyncClient(timeout=10) as http:
            client = TmsClient(http=tms_http, tenant="t", key="test-key", limiter=Limiter(limit=10**6))

            async def tms_for(_tenant):
                return client

            model = llm.DEFAULT_MODEL
            understand = Cached(partial(llm.understand, pool, partial(llm.call_model, http, env_value("LLM_API_KEY"), model), model))
            service = Service(pool, Crypto(Fernet.generate_key().decode(), "eval"), Writer(pool), tms_for,
                              no_model if backup_only else understand, lambda: NOW, "the help desk")
            gate = asyncio.Semaphore(4)

            async def one(number, row):
                async with gate:
                    got = await play(service, fake, pool, number, row)
                    if number % 25 == 0:
                        print(f"  {number}/{len(used)}", flush=True)
                    return row, got

            results = await asyncio.gather(*(one(n, row) for n, row in enumerate(used)))
        async with pool.connection() as conn:
            calls = await (await conn.execute("SELECT ok, latency_ms, input_tokens, output_tokens, error FROM llm_calls")).fetchall()
    finally:
        await pool.close()
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
    report(rows, with_messages, used, results, calls, understand, backup_only)


def report(rows, with_messages, used, results, calls, understand, backup_only):
    measures = ("action", "slot", "date", "address", "language")
    table = {lang: defaultdict(lambda: [0, 0]) for lang in ("en", "hi", "hinglish", "ta", "all")}
    failures, wrong = [], Counter()
    model_language = defaultdict(lambda: [0, 0])
    for row, got in results:
        checks = score(row, got)
        for lang in (row["language"], "all"):
            for measure, passed in checks.items():
                table[lang][measure][0] += passed
                table[lang][measure][1] += 1
        if not checks["no_wrong_write"]:
            wrong[row["language"]] += 1
        said = understand.model_language.get(got["case_id"])
        if said and said != "failed":
            model_language[row["language"]][0] += said == row["language"]
            model_language[row["language"]][1] += 1
        bad = [m for m, passed in checks.items() if not passed]
        if bad:
            failures.append(f"{row['conversation_id']} {row['language']} {row['reason_code']} gold={row['gold']}\n"
                            f"  said={row['customer_turns']}\n  failed={bad} predicted={predicted_action(got)}"
                            f" writes={got['writes']} replies={got['templates']}")

    def pct(pair):
        return f"{100 * pair[0] / pair[1]:.1f}% ({pair[0]}/{pair[1]})" if pair[1] else "-"

    latencies = sorted(c[1] for c in calls)
    answered = [c for c in calls if c[0]]
    tokens_in, tokens_out = sum(c[2] or 0 for c in answered), sum(c[3] or 0 for c in answered)
    cost = tokens_in / 1e6 * PRICE_IN + tokens_out / 1e6 * PRICE_OUT
    lines = [
        "# AI evaluation", "",
        f"`scripts/eval_ai.py`, {datetime.now(IST):%d %B %Y %H:%M} IST. Real privacy gate, `{llm.DEFAULT_MODEL}` and rules;"
        " fake TMS; clock fixed at Monday 28 December 2026, 08:00 IST.",
        f"Gold set: {len(rows)} conversations, {len(with_messages)} with messages. Scored {len(used)}"
        f" ({len(with_messages) - len(used)} left out: they contain a prompt example, or --limit)."
        f" The {len(rows) - len(with_messages)} silent ones need the Phase 3 worker.", "",
        "| Language | " + " | ".join(m.title() for m in measures) + " | Conversations with a wrong write |",
        "|---" * (len(measures) + 2) + "|",
        *(f"| {lang} | " + " | ".join(pct(table[lang][m]) for m in measures)
          + f" | {sum(wrong.values()) if lang == 'all' else wrong[lang]} |" for lang in table),
        "",
        "Language is the language the agent replies in at the end. The model's own label for the messages it saw: "
        + ", ".join(f"{lang} {pct(pair)}" for lang, pair in sorted(model_language.items())) + ".", "",
        "## Model calls",
        f"- The key is on Google's free tier ({PER_MINUTE} inputs a minute here). A refused input was tried again, up to {ROUNDS} times.",
        f"- {len(calls)} calls for {len(understand.done)} distinct inputs; {len(calls) - len(answered)} failed "
        f"({dict(Counter(c[4] for c in calls if not c[0]))}); {understand.failures} inputs ended as `unclear` after both tries.",
        f"- Latency: median {statistics.median(latencies)} ms, 95th percentile {latencies[int(len(latencies) * 0.95)]} ms." if latencies else "",
        f"- Tokens: {tokens_in} in, {tokens_out} out. Cost ${cost:.4f}, about ₹{cost * INR_PER_USD / max(len(answered), 1):.4f}"
        " per answered call (answered calls only).",
    ]
    out, failed_file = REPORT, FAILURES
    if backup_only:  # no model was called, so only the table applies
        out, failed_file = ROOT / "results/EVAL_BACKUP.md", FAILURES.with_name("eval_backup_failures.txt")
        lines = ["# Backup evaluation (no LLM)", "",
                 f"`scripts/eval_ai.py --backup-only`, {datetime.now(IST):%d %B %Y %H:%M} IST. Every model call fails, so this"
                 " measures the privacy gate, the word-matching backup and the rules.",
                 f"Gold set: scored {len(used)} conversations. Not held out: the word lists were written with the gold set visible.",
                 "", *[line for line in lines if line.startswith("|")]]
    out.write_text("\n".join(lines) + "\n")
    failed_file.write_text("\n\n".join(failures) + "\n")
    print("\n".join(lines))
    print(f"\n{len(failures)} conversations with any failed check: {failed_file}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--limit", type=int)
    args.add_argument("--backup-only", action="store_true")
    options = args.parse_args()
    asyncio.run(run(options.limit, options.backup_only))
