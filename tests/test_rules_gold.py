"""RULES TEST. It does not measure AI accuracy.

The meaning of each message is built by hand from the gold label, so no LLM and no privacy gate
decides it. Address messages use the real local parser. This shows that, once a message is
understood correctly, the rules reach the gold action. The clock is Monday 28 December 2026, 08:00 IST.
"""
from collections import Counter
from dataclasses import replace
from datetime import timedelta

from app.agent.address import parse_address
from app.agent.rules import Action, decide, patch_address
from tests.gold import gold_rows
from tests.test_rules import MONDAY, after, case, names, said

DAYS = {1: "tomorrow", 2: "day_after_tomorrow"}
FIRST_MESSAGE = {
    "rto": "refuse", "prepaid": "pay_online", "opt_out": "opt_out",
    "close_politely": "abuse", "no_promise": "wants_offer", "redirect": "off_topic",
}


def run(row):
    """Return the failures for one conversation."""
    gold, action = row["gold"], row["gold"]["action"]
    context = case(reason_code=row["reason_code"])
    messages = row["customer_turns"]
    confirms = action in ("reattempt", "address_update", "rto", "prepaid")
    for text in messages[:-1] if confirms else messages:
        if action == "address_update":
            context = patch_address(context, parse_address(text))
            got = decide(said("fix_address"), context)
            if got.action == Action("check_pincode"):
                context = replace(context, address_check="served")
                got = decide(said("fix_address"), context)
        elif action == "reattempt":
            got = decide(said("reschedule", day=DAYS[gold["day_offset"]], slot=gold["slot"]), context)
        else:
            got = decide(said(FIRST_MESSAGE[action]), context)
        context = after(context, got)
    if confirms:
        got = decide(said("yes"), context)

    write = {"reattempt": "reattempt", "address_update": "address", "rto": "rto", "prepaid": "prepaid"}.get(action)
    checks = {}
    if write:
        checks["write"] = got.action == Action("write", write)
    if action == "reattempt":
        checks["date"] = (got.draft.date, got.draft.slot) == (MONDAY.date() + timedelta(days=gold["day_offset"]), gold["slot"])
    if action == "address_update":
        checks["address"] = all(getattr(got.draft, f) == gold[f] for f in ("line1", "landmark", "pincode"))
    if action == "opt_out":
        checks["opt_out"] = got.action == Action("opt_out") and got.outcome == "opted_out"
    if action == "close_politely":
        checks["closed"] = got.outcome == "closed_politely" and got.action is None
    if action == "no_promise":
        checks["refused"] = names(got) == ["no_offer"] and got.action is None
    if action == "redirect":
        checks["redirected"] = names(got)[0] == "off_topic" and got.action is None
    return [(row["conversation_id"], action, name) for name, passed in checks.items() if not passed]


def test_rules_reach_the_gold_action_for_279_conversations_with_messages():
    rows = gold_rows()
    with_messages = [row for row in rows if row["customer_turns"]]
    assert (len(with_messages), len(rows) - len(with_messages)) == (279, 21)
    failures = [failure for row in with_messages for failure in run(row)]
    assert not failures, (len(failures), Counter(f[1] for f in failures), failures[:5])


def test_the_21_silent_conversations_are_timer_behaviour():
    """Not covered: the reminder and desk handoff need the worker, which is not built yet."""
    silent = [row for row in gold_rows() if not row["customer_turns"]]
    assert len(silent) == 21 and {row["gold"]["action"] for row in silent} == {"no_reply"}
