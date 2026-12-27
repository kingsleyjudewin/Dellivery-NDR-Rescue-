"""One test per rule in app/agent/rules.py, then the cases that cross rows."""
import ast
import builtins
import itertools
import socket
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from app.agent.address import AddressParts
from app.agent.dates import IST
from app.agent.replies import PLACEHOLDERS
from app.agent.rules import Action, DecisionContext, Draft, Understanding, decide, patch_address

MONDAY = datetime(2026, 12, 28, 8, tzinfo=IST)
TOMORROW = date(2026, 12, 29)
ADDRESS = dict(line1="Flat 1, MG Road", landmark="the park", pincode="560001")
ALLOWED = {  # the "Case stages" table in ARCHITECTURE.md
    "new": {"awaiting_customer", "awaiting_confirmation", "closed"},
    "awaiting_customer": {"awaiting_customer", "awaiting_confirmation", "closed"},
    "awaiting_confirmation": {"executing", "awaiting_customer", "awaiting_confirmation", "closed"},
    "executing": {"executing", "closed", "awaiting_customer"},
    "closed": {"closed"},
}


def said(intent, **values):
    base = dict(intent=intent, day="none", day_of_month=None, slot="none", question="none", language="en", abusive=False)
    return Understanding(**(base | values))


def case(stage="awaiting_customer", **values):
    return DecisionContext(**(dict(now=MONDAY, stage=stage, reason_code="CUSTOMER_NOT_REACHABLE") | values))


def confirming(action="reattempt", **values):
    draft = Draft(action=action, date=TOMORROW, slot="evening") if action == "reattempt" else Draft(action=action, **values.pop("fields", {}))
    pending = {"reattempt": "slot"}.get(action, action)
    return case("awaiting_confirmation", draft=draft, pending=pending, **values)


def names(decision):
    return [reply.template for reply in decision.replies]


def after(context, decision):
    """The context for the next message, as the caller would build it."""
    pending = None
    if decision.stage == "awaiting_confirmation":
        pending = {"reattempt": "slot"}.get(decision.draft.action, decision.draft.action)
    return replace(context, stage=decision.stage, draft=decision.draft, pending=pending, owner=decision.owner,
                   outcome=decision.outcome, unclear_count=decision.unclear_count,
                   pincode_refusals=decision.pincode_refusals, outside_window_requests=decision.outside_window_requests)


# ---- one test per row ----

def test_row_01_opt_out():
    for stage in ("new", "awaiting_customer", "awaiting_confirmation", "executing"):
        got = decide(said("opt_out"), case(stage))
        assert (names(got), got.stage, got.outcome, got.action) == (["done_opt_out"], "closed", "opted_out", Action("opt_out"))
    assert decide(said("opt_out"), case(owner="human")).action == Action("opt_out")


@pytest.mark.parametrize("intent, reason", [
    ("wants_human", "asked_for_person"), ("reports_fraud", "fraud"), ("payment_failed", "payment_failed")])
def test_rows_02_to_04_go_to_the_desk_with_a_reason(intent, reason):
    got = decide(said(intent), case())
    assert (names(got), got.owner, got.action) == (["to_desk"], "human", Action("hand_off", reason))


def test_row_05_nothing_new_is_written_while_a_write_is_running():
    request = decide(said("reschedule", day="tomorrow", slot="morning"), case("executing"))
    assert (names(request), request.stage, request.action.reason) == (["write_unknown"], "executing", "new_request_during_write")
    other = decide(said("yes"), case("executing"))
    assert (names(other), other.action) == (["write_unknown"], None)


def test_row_06_yes_writes_the_draft():
    for action in ("reattempt", "prepaid", "rto"):
        got = decide(said("yes"), confirming(action))
        assert (got.stage, got.replies, got.action) == ("executing", (), Action("write", action))
    got = decide(said("yes"), confirming("address", fields=ADDRESS, address_check="served"))
    assert got.action == Action("write", "address")


def test_row_06_yes_after_the_slot_started_offers_the_next_one_instead_of_writing():
    stale = confirming(now=datetime(2026, 12, 29, 17, tzinfo=IST))
    got = decide(said("yes"), stale)
    assert got.action is None and got.stage == "awaiting_confirmation"
    assert (names(got), got.draft.date, got.draft.slot) == (["offer_slot_passed"], date(2026, 12, 30), "morning")


def test_row_06_an_unchecked_address_is_never_written():
    got = decide(said("yes"), confirming("address", fields=ADDRESS))
    assert got.action == Action("check_pincode")


def test_row_07_no_asks_what_to_change_and_keeps_the_draft():
    context = confirming()
    got = decide(said("no"), context)
    assert (names(got), got.stage, got.draft) == (["ask_change"], "awaiting_customer", context.draft)


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_row_08_yes_or_no_with_nothing_to_confirm_is_ambiguous(answer):
    got = decide(said(answer), case())
    assert (names(got), got.action, got.unclear_count) == (["unclear", "ask_day_slot"], None, 1)


def test_row_09_day_and_slot_are_repeated_with_a_real_date():
    got = decide(said("reschedule", day="tomorrow", slot="evening"), case())
    assert got.stage == "awaiting_confirmation" and got.action is None
    assert got.replies[0].template == "confirm_slot"
    assert got.replies[0].params == {"date": TOMORROW, "slot": "evening"}


@pytest.mark.parametrize("values, question", [
    (dict(day="tomorrow"), "ask_slot"), (dict(slot="evening"), "ask_day"), ({}, "ask_day_slot"),
    (dict(day="date", slot="evening"), "ask_day")])
def test_row_10_only_the_missing_part_is_asked(values, question):
    got = decide(said("reschedule", **values), case())
    assert (names(got), got.stage) == ([question], "awaiting_customer")


def test_row_11_a_complete_address_needs_a_pincode_check():
    context = patch_address(case(), AddressParts(**ADDRESS))
    got = decide(said("fix_address"), context)
    assert (got.action, got.replies, got.stage) == (Action("check_pincode"), (), "awaiting_customer")


def test_row_12_a_served_address_is_repeated_back():
    found = ADDRESS | {"city": "Pune"}  # the city is read back too
    context = replace(patch_address(case(), AddressParts(**found)), address_check="served")
    got = decide(said("fix_address"), context)
    assert (names(got), got.stage, got.replies[0].params) == (["confirm_address"], "awaiting_confirmation", found)


@pytest.mark.parametrize("missing, question", [
    ("line1", "ask_line1"), ("landmark", "ask_landmark"), ("pincode", "ask_pincode")])
def test_row_13_asks_only_for_the_missing_part(missing, question):
    context = patch_address(case(), AddressParts(**{k: v for k, v in ADDRESS.items() if k != missing}))
    assert names(decide(said("fix_address"), context)) == [question]


def test_row_13_an_unserved_pincode_twice_goes_to_the_desk():
    context = replace(patch_address(case(), AddressParts(**ADDRESS)), address_check="not_served")
    first = decide(said("fix_address"), context)
    assert (names(first), first.draft.pincode, first.draft.line1) == (["pincode_not_served"], None, ADDRESS["line1"])
    second_try = patch_address(after(context, first), AddressParts(pincode="560002"))
    assert second_try.address_check == "unchecked"
    second = decide(said("fix_address"), replace(second_try, address_check="not_served"))
    assert second.action == Action("hand_off", "pincode_refused")


def test_row_14_pay_online():
    got = decide(said("pay_online"), case())
    assert (names(got), got.draft.action, got.stage) == (["confirm_prepaid"], "prepaid", "awaiting_confirmation")


@pytest.mark.parametrize("intent, reply", [("deny_order", "confirm_not_ordered"), ("refuse", "confirm_return")])
def test_rows_15_and_16_return_needs_a_yes(intent, reply):
    got = decide(said(intent), case())
    assert (names(got), got.draft.action, got.action) == ([reply], "rto", None)


def test_row_17_no_offer_and_a_pending_confirmation_is_asked_again():
    assert names(decide(said("wants_offer"), case())) == ["no_offer"]
    got = decide(said("wants_offer"), confirming())
    assert names(got) == ["no_offer", "confirm_slot"] and got.action is None


@pytest.mark.parametrize("question, reply", [
    ("what_order", "answer_order"), ("amount", "answer_order"), ("who_are_you", "opening"),
    ("why_failed", "why_CUSTOMER_NOT_REACHABLE"), ("when", "desk_contact"), ("other", "desk_contact")])
def test_row_18_questions_are_answered_and_the_open_question_repeated(question, reply):
    assert names(decide(said("question", question=question), case())) == [reply, "ask_day_slot"]


def test_row_18_off_topic_and_unknown_reason():
    assert names(decide(said("off_topic"), confirming())) == ["off_topic", "confirm_slot"]
    unknown = case(reason_code="SOMETHING_NEW")
    assert names(decide(said("question", question="why_failed"), unknown))[0] == "desk_contact"


def test_row_19_a_second_unclear_message_goes_to_the_desk():
    context = case()
    first = decide(said("unclear"), context)
    assert (names(first), first.owner) == (["unclear", "ask_day_slot"], "agent")
    second = decide(said("unclear"), after(context, first))
    assert (names(second), second.owner, second.action) == (["to_desk"], "human", Action("hand_off", "unclear"))


def test_row_19_an_understood_message_resets_the_count():
    assert decide(said("pay_online"), case(unclear_count=1)).unclear_count == 0


def test_row_20_abuse_closes_politely_without_opting_out():
    got = decide(said("abuse", abusive=True), case())
    assert (names(got), got.stage, got.outcome, got.action) == (["polite_close"], "closed", "closed_politely", None)


# ---- across rows ----

def test_yes_but_morning_keeps_the_date():
    got = decide(said("reschedule", slot="morning"), confirming())
    assert (got.draft.date, got.draft.slot, got.stage, got.action) == (TOMORROW, "morning", "awaiting_confirmation", None)


def test_a_new_day_keeps_the_slot():
    got = decide(said("reschedule", day="in_3_days"), confirming())
    assert (got.draft.date, got.draft.slot) == (date(2026, 12, 31), "evening")


def test_changed_mind_replaces_the_pending_action():
    context = confirming()
    refused = decide(said("refuse"), context)
    assert (refused.draft.action, refused.draft.date) == ("rto", TOMORROW)
    assert decide(said("yes"), after(context, refused)).action == Action("write", "rto")


def test_abuse_with_a_usable_request_is_handled_as_the_request():
    got = decide(said("reschedule", day="tomorrow", slot="evening", abusive=True), case())
    assert names(got) == ["confirm_slot"] and got.outcome is None


def test_a_second_request_outside_the_window_goes_to_the_desk():
    context = case()
    first = decide(said("reschedule", day="later", slot="morning"), context)
    assert names(first) == ["offer_window"]
    second = decide(said("reschedule", day="sat"), after(context, first))
    assert second.action == Action("hand_off", "outside_window")


def test_a_sunday_request_is_explained_when_the_slot_arrives_later():
    saturday = case(now=datetime(2027, 1, 2, 8, tzinfo=IST))
    first = decide(said("reschedule", day="sun"), saturday)
    assert names(first) == ["sunday_ask_slot"]  # said at once (26 December), and the slot is still asked for
    assert first.draft.date == date(2027, 1, 3)  # the wanted day is kept until it is offered
    second = decide(said("reschedule", slot="morning"), after(saturday, first))
    assert (names(second), second.draft.date) == (["offer_sunday"], date(2027, 1, 4))


def test_a_wrong_length_pincode_clears_the_old_one():
    context = patch_address(case(), AddressParts(**ADDRESS))
    changed = patch_address(context, AddressParts(bad_pincode=True))
    assert names(decide(said("fix_address"), changed)) == ["bad_pincode", "ask_pincode"]


# ---- reopening ----

def closed(outcome, **values):
    return case("closed", outcome=outcome, **values)


REQUEST = said("reschedule", day="tomorrow", slot="morning")


@pytest.mark.parametrize("outcome", ["reattempt", "address", "prepaid", "closed_politely"])
def test_reopening_checks_the_shipment_first_then_links_a_new_case(outcome):
    assert decide(REQUEST, closed(outcome)).action == Action("check_shipment")
    assert decide(REQUEST, closed(outcome, shipment_check="allows_change")).action == Action("new_case")
    blocked = decide(REQUEST, closed(outcome, shipment_check="blocks_change"))
    assert (names(blocked), blocked.action.reason) == (["to_desk"], "after_close")


@pytest.mark.parametrize("outcome", ["rto", "superseded", "closed_by_desk"])
def test_other_outcomes_go_to_the_desk(outcome):
    got = decide(REQUEST, closed(outcome))
    assert got.action == Action("hand_off", "after_close", "reschedule") and got.stage == "closed"


def test_opted_out_gets_no_reply_to_anything():
    for understanding in (REQUEST, said("opt_out"), said("wants_human")):
        got = decide(understanding, closed("opted_out"))
        assert (got.replies, got.action) == ((), None)


@pytest.mark.parametrize("outcome, reply", [
    ("reattempt", "done_reattempt"), ("address", "done_address"), ("prepaid", "done_prepaid"),
    ("rto", "done_return"), ("closed_politely", "desk_contact")])
def test_thanks_after_closing_repeats_the_outcome_once_without_desk_work(outcome, reply):
    draft = Draft("reattempt", TOMORROW, "evening")
    first = decide(said("acknowledge"), closed(outcome, draft=draft))
    assert (names(first), first.action, first.stage) == ([reply], None, "closed")
    again = decide(said("acknowledge"), closed(outcome, draft=draft, outcome_repeated=True))
    assert (again.replies, again.action) == ((), None)


def test_thanks_after_opting_out_stays_silent():
    got = decide(said("acknowledge"), closed("opted_out"))
    assert (got.replies, got.action) == ((), None)


def test_stop_on_a_closed_case_opts_out_and_leaves_it_closed():
    got = decide(said("opt_out"), closed("rto"))
    assert (got.action, got.stage, got.outcome) == (Action("opt_out"), "closed", "rto")


def test_fraud_on_a_closed_case_is_recorded_for_audit():
    assert decide(said("reports_fraud"), closed("rto")).action == Action("hand_off", "after_close", "reports_fraud")


# ---- properties that must always hold ----

def every_situation():
    intents = Understanding.model_fields["intent"].annotation.__args__
    drafts = [Draft(), Draft("reattempt", TOMORROW, "evening"), Draft("address", **ADDRESS), Draft("prepaid"), Draft("rto")]
    stages = ("new", "awaiting_customer", "awaiting_confirmation", "executing", "closed")
    for intent, stage, draft in itertools.product(intents, stages, drafts):
        if stage == "awaiting_confirmation" and draft.action is None:
            continue
        pending = {"reattempt": "slot"}.get(draft.action, draft.action) if stage == "awaiting_confirmation" else None
        outcome = "address" if stage == "closed" else None
        yield said(intent, question="other"), case(stage, draft=draft, pending=pending, outcome=outcome, address_check="served")


def test_every_intent_in_every_stage_obeys_the_rules():
    case_facts = {"brand", "item", "amount", "desk_contact"}
    for understanding, context in every_situation():
        got = decide(understanding, context)
        assert got.stage in ALLOWED[context.stage], (understanding.intent, context.stage, got.stage)
        if got.action and got.action.kind == "write":
            assert understanding.intent == "yes" and context.stage == "awaiting_confirmation"
        for reply in got.replies:
            assert set(reply.params) == PLACEHOLDERS[reply.template] - case_facts, reply


def test_decide_does_no_io(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("I/O inside decide()")

    situations = list(every_situation())
    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    for understanding, context in situations:
        decide(understanding, context)


@pytest.mark.parametrize("module", ["rules.py", "dates.py"])
def test_the_clock_is_never_read(module):
    tree = ast.parse((Path(__file__).parents[1] / "app/agent" / module).read_text())
    calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert not calls & {"now", "today", "utcnow", "time"}
