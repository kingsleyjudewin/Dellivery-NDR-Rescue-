"""Full conversations through the HTTP endpoints against the live sandbox, each checked in the TMS.

Usage: uv run python scripts/eval_live.py                      # starts the app here, on a throwaway database
       uv run python scripts/eval_live.py --url https://...    # against a deployed app
With --url nothing of the server's is read: the wording and language of each reply are recognised from its text,
and the desk's sandbox key is left alone (a STOP there would block the shared test phone for the desk).
Writes results/EVAL_LIVE.md (no transcripts) and the transcripts to the git-ignored tests/data/private/.
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import httpx
import psycopg

import tms_lib
from app.agent.dates import IST, to_ist
from app.agent.replies import TEMPLATES
from live_scenarios import CNR, NOTHING, SCENARIOS, STOPS

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
SECONDS_BETWEEN_TURNS = 5  # the free LLM tier allows 15 requests a minute
REPORT = ROOT / "results/EVAL_LIVE.md"
TRANSCRIPTS = ROOT / "tests/data/private/eval_live_transcripts.json"
LOG = ROOT / "tests/data/private/eval_live_server.log"
EVENTS = {"reattempt": ["REATTEMPT_SCHEDULED"], "changed": ["REATTEMPT_SCHEDULED"] * 2, "address": ["ADDRESS_UPDATED"],
          "prepaid": ["PAYMENT_LINK_SENT"], "rto": ["RTO_CONFIRMED"], "opted_out": ["CUSTOMER_OPTED_OUT"], "nothing": []}

tms_lib.PER_MINUTE = 10  # the app shares the key; leave it most of the 30
reply_ms: list[float] = []
last_turn = [0.0]


def delivery_date(day: str, today) -> str:
    """The date we expect to be booked: a Sunday moves to Monday."""
    offsets = {"+1": 1, "sun": (6 - today.weekday()) % 7, "mon": (0 - today.weekday()) % 7}
    date = today + timedelta(days=offsets[day])
    return (date + timedelta(days=date.weekday() == 6)).isoformat()


def post(http, path, body) -> tuple[int, dict]:
    started = time.monotonic()
    response = http.post(path, json=body)
    reply_ms.append((time.monotonic() - started) * 1000)
    return response.status_code, response.json()


def say(http, case_id, text) -> tuple[int, list[str]]:
    time.sleep(max(0, last_turn[0] + SECONDS_BETWEEN_TURNS - time.monotonic()))
    last_turn[0] = time.monotonic()
    status, body = post(http, f"/api/eval/conversations/{case_id}/messages", {"text": text})
    return status, [m["text"] for m in body.get("messages", [])]


def new_ndr(sandbox, language, reason) -> str:
    made = sandbox.retrying("POST", "/v1/sandbox/ndr",
                            {"reason_code": reason, "language": language, "customer_name": "Test Customer"})
    return made["response"]["awb"]


def compare(shipment: dict, expected: tuple, today) -> list[str]:
    """What the TMS shows against what the conversation should have done."""
    kind = expected[0]
    events = [e["event"] for e in shipment["timeline"] if e["event"] != "DELIVERY_FAILED"]
    problems = [] if events == EVENTS[kind] else [f"TMS events {events}, expected {EVENTS[kind]}"]
    if kind in ("reattempt", "changed"):
        want = {"date": delivery_date(expected[1], today), "slot": expected[2]}
        if shipment["next_attempt"] != want:
            problems.append(f"TMS next_attempt {shipment['next_attempt']}, expected {want}")
    if kind == "address":
        got = shipment["address"]
        want = dict(zip(("line1", "landmark", "pincode"), expected[1:]))
        problems += [f"TMS {k} {got.get(k)!r}, expected {v!r}" for k, v in want.items() if got.get(k) != v]
    if kind == "prepaid" and shipment["payment_mode"] != "PREPAID_PENDING":
        problems.append(f"TMS payment_mode {shipment['payment_mode']}")
    if shipment["opted_out"] != (kind == "opted_out"):
        problems.append(f"TMS opted_out {shipment['opted_out']}")
    return problems


def stored(db_url, awb) -> tuple[list[str], str]:
    with psycopg.connect(db_url) as conn:
        templates = [r[0] for r in conn.execute("SELECT m.template FROM messages m JOIN cases c ON c.id=m.case_id"
                                                " WHERE c.awb=%s AND m.sender='agent' ORDER BY m.id", (awb,))]
        language = conn.execute("SELECT language FROM cases WHERE awb=%s ORDER BY created_at DESC LIMIT 1", (awb,)).fetchone()
    return templates, language[0] if language else ""


# The most specific wording is tried first: "{date}, {slot}. Is that correct?" also fits an address.
WORDING = [(name, language, re.compile(".+?".join(re.escape(part) for part in re.split(r"\{\w+\}", text)), re.DOTALL))
           for name, language, text in sorted(((n, lang, t) for n, w in TEMPLATES.items() for lang, t in w.items()),
                                              key=lambda item: -len(re.sub(r"\{\w+\}", "", item[2])))]


def recognised(replies: list[str]) -> tuple[list[str], str]:
    """The templates and the last language of the agent's messages, from their text alone."""
    found = [next(((name, lang) for name, lang, pattern in WORDING if pattern.fullmatch(text)), ("?", "")) for text in replies]
    return [name for name, _ in found], found[-1][1] if found else ""


def converse(http, sandbox, key, db_url, today, name, language, reason, turns, expected, templates) -> dict:
    awb = new_ndr(sandbox, language, reason)
    status, body = post(http, "/api/eval/conversations", {"awb": awb, "tms_api_key": key})
    result = {"name": name, "language": language, "expected": expected[0], "awb": awb, "turns": [], "problems": []}
    if status != 200:
        result["problems"] = [f"start answered {status} {body}"]
        return result
    result["turns"].append({"agent": [m["text"] for m in body["messages"]]})
    for text in turns:
        status, said = say(http, body["conversation_id"], text)
        result["turns"].append({"customer": text, "agent": said, "status": status})
        if status != 200:
            result["problems"].append(f"message answered {status}")
    shipment = sandbox.retrying("GET", f"/v1/shipments/{awb}")["response"]
    seen, spoke = stored(db_url, awb) if db_url else recognised([t for turn in result["turns"] for t in turn["agent"]])
    result["problems"] += compare(shipment, expected, today)
    result["problems"] += [f"reply '{t}' never sent" for t in templates if t not in seen]
    if spoke != language:
        result["problems"].append(f"agent replied in {spoke}, expected {language}")
    result["templates"] = seen
    return result


def run_all(http, db_url, names) -> list[dict]:
    today = to_ist(datetime.now(IST)).date()
    keys = [tms_lib.tenant_key(name) for name in names]
    sandboxes = [tms_lib.Sandbox(key) for key in keys]
    results = []
    for number, scenario in enumerate(SCENARIOS, 1):
        results.append(converse(http, sandboxes[0], keys[0], db_url, today, *scenario))
        print(number, results[-1]["name"], results[-1]["language"], results[-1]["problems"] or "PASS", flush=True)
    for number, (name, language, text) in enumerate(STOPS, 1):
        sandbox, key = sandboxes[number % len(keys)], keys[number % len(keys)]
        result = converse(http, sandbox, key, db_url, today, name, language, CNR, [text, "kal aana"],
                          ("opted_out",), ["done_opt_out"])
        replies = [turn["agent"] for turn in result["turns"][1:]]
        if [len(r) for r in replies] != [1, 0]:
            result["problems"].append(f"expected one confirmation then silence, got {[len(r) for r in replies]}")
        results.append(result)
        print(len(results), name, language, result["problems"] or "PASS", flush=True)
    # Eval tenants block by AWB, because every sandbox-made NDR shares one phone. The desk blocks by phone (pytest).
    after = converse(http, sandboxes[0], keys[0], db_url, today, "new NDR after STOP, same phone", "en", CNR, [], NOTHING, [])
    after["problems"] = [p for p in after["problems"] if "replied in" not in p]
    if not (after["turns"] and after["turns"][0].get("agent")):
        after["problems"].append("the next AWB got no opening message")
    results.append(after)
    print(len(results), after["name"], after["problems"] or "PASS")
    return results


def write_report(results, where, db_url, server_log) -> None:
    passed = sum(not r["problems"] for r in results)
    times = sorted(reply_ms)
    lines = ["# Live evaluation", "",
             f"`scripts/eval_live.py`, {datetime.now(IST):%d %B %Y %H:%M} IST, against {where}. Live sandbox, live model"
             " (free tier). After each conversation the shipment was read from the TMS and compared.", "",
             f"**{passed} of {len(results)} conversations passed.**", "",
             "| # | Scenario | Language | TMS change expected | Result |", "|---|---|---|---|---|"]
    lines += [f"| {n} | {r['name']} | {r['language']} | {r['expected']} | {'PASS' if not r['problems'] else 'FAIL: ' + '; '.join(r['problems'])} |"
              for n, r in enumerate(results, 1)]
    lines += ["", "## Time and cost",
              f"- Reply time over {len(times)} requests: median {statistics.median(times):.0f} ms, 95th percentile "
              f"{times[int(len(times) * 0.95)]:.0f} ms, slowest {times[-1]:.0f} ms."]
    if db_url:
        lines += _server_facts(db_url, server_log, len(results))
    REPORT.write_text("\n".join(lines) + "\n")
    TRANSCRIPTS.write_text(json.dumps(results, indent=1, ensure_ascii=False))


def _server_facts(db_url, server_log, conversations) -> list[str]:
    """Only when the app runs here: model calls, writes and what the log holds."""
    with psycopg.connect(db_url) as conn:
        calls, failed, tokens_in, tokens_out = conn.execute(
            "SELECT count(*), count(*) FILTER (WHERE NOT ok), coalesce(sum(input_tokens),0), coalesce(sum(output_tokens),0)"
            " FROM llm_calls").fetchone()
        writes = conn.execute("SELECT status, count(*) FROM tms_writes GROUP BY 1 ORDER BY 1").fetchall()
    cost = tokens_in / 1e6 * 0.25 + tokens_out / 1e6 * 1.50
    keys = [tms_lib.env_value(k) for k in ("TMS_API_KEY", "TMS_SANDBOX_2", "TMS_SANDBOX_3", "TMS_SANDBOX_4", "LLM_API_KEY")]
    found = [label for label, present in (("a key", any(k and k in server_log for k in keys)),
                                          ("a phone number", _has_phone(server_log))) if present]
    return [f"- Model: {calls} calls, {failed} failed; {tokens_in} tokens in, {tokens_out} out.",
            f"- Cost at paid-tier prices: ${cost:.4f} in total, about ₹{cost * 90 / conversations:.4f} a conversation (₹90 to the dollar, assumed).",
            f"- TMS writes by final status: {dict(writes)}.",
            f"- Keys or phone numbers found in the server log: {', '.join(found) or 'none'} ({len(server_log.splitlines())} lines)."]


def wait_until_up(http) -> None:
    for _ in range(300):
        try:
            if http.get("/healthz").status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)
    raise SystemExit("The app did not answer /healthz")


def against(url: str) -> None:
    with httpx.Client(base_url=url.rstrip("/"), timeout=150) as http:
        wait_until_up(http)
        results = run_all(http, None, ("TMS_SANDBOX_2", "TMS_SANDBOX_3", "TMS_SANDBOX_4"))
    write_report(results, url, None, "")
    print("report:", REPORT)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="a deployed app")
    args = parser.parse_args()
    if args.url:
        return against(args.url)
    admin_url, name = tms_lib.env_value("DATABASE_URL"), f"live_{uuid.uuid4().hex[:8]}"
    db_url = psycopg.conninfo.make_conninfo(admin_url, dbname=name)
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    settings = {k: tms_lib.env_value(k) for k in ("LLM_API_KEY", "ENCRYPTION_KEY", "PII_PEPPER", "DESK_CONTACT")}
    settings = {k: v.strip('"') for k, v in settings.items()}
    env = os.environ | settings | {"DATABASE_URL": db_url, "EVAL_ENDPOINTS_ENABLED": "true"}
    if groq := tms_lib.env_value("GROQ_API_KEY"):
        env["GROQ_API_KEY"] = groq
    with LOG.open("w") as log:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT)],
                                  cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        with httpx.Client(base_url=BASE, timeout=90) as http:
            wait_until_up(http)
            results = run_all(http, db_url, ("TMS_API_KEY", "TMS_SANDBOX_2", "TMS_SANDBOX_3", "TMS_SANDBOX_4"))
        write_report(results, "the app on this machine", db_url, LOG.read_text())
        print("report:", REPORT)
    finally:
        server.terminate()
        server.wait(timeout=20)
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def _has_phone(text: str) -> bool:
    return bool(re.search(r"(?<![\w.])[6-9]\d{9}(?![\w.])", text))


if __name__ == "__main__":
    main()
