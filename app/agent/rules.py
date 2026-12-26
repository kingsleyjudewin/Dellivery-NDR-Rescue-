"""Every business decision. Pure: no database, network or clock.

The decision table, draft patching and closed cases are in docs/architecture/06_RECOVERY_RULES.md.
decide() never does anything itself. It returns replies, the new state and at most one action,
and the caller carries them out.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from app.agent.dates import fit_date, wanted_date

if TYPE_CHECKING:  # type hint only: importing address.py would read vocabulary.yaml
    from app.agent.address import AddressParts

REQUESTS = ("reschedule", "fix_address", "pay_online", "refuse", "deny_order")
REOPENABLE = ("reattempt", "address", "prepaid", "closed_politely")
ADDRESS_FIELDS = ("line1", "landmark", "pincode")
SHOWN_FIELDS = ("line1", "landmark", "city", "pincode")  # read back before the yes
FIRST_QUESTION = {"ADDRESS_ISSUE": "ask_address", "CUSTOMER_REFUSED": "ask_refused", "COD_NOT_READY": "ask_cod"}
KNOWN_REASONS = ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", *FIRST_QUESTION)
SLOT_REPLY = {"ok": "confirm_slot", "sunday": "offer_sunday", "window": "offer_window", "slot_passed": "offer_slot_passed"}


class Understanding(BaseModel):
    """What the customer's message means. Produced by the LLM, or locally by the privacy gate."""

    model_config = ConfigDict(extra="forbid")
    intent: Literal["reschedule", "pay_online", "refuse", "deny_order", "fix_address", "yes", "no",
                    "wants_offer", "opt_out", "abuse", "off_topic", "question", "wants_human",
                    "reports_fraud", "payment_failed", "acknowledge", "unclear"]
    day: Literal["today", "tomorrow", "day_after_tomorrow", "in_3_days", "later",
                 "mon", "tue", "wed", "thu", "fri", "sat", "sun", "date", "none"]
    day_of_month: int | None
    slot: Literal["morning", "afternoon", "evening", "any", "none"]
    question: Literal["what_order", "amount", "who_are_you", "why_failed", "when", "where", "other", "none"]
    language: Literal["en", "hi", "hinglish", "ta", "unknown"]
    abusive: bool


@dataclass(frozen=True)
class Draft:
    """The change being collected. Patched field by field, never replaced as a whole."""

    action: str | None = None  # reattempt, address, prepaid or rto
    date: date | None = None
    slot: str | None = None
    line1: str | None = None
    landmark: str | None = None
    pincode: str | None = None
    city: str | None = None


@dataclass(frozen=True)
class DecisionContext:
    now: datetime
    stage: str
    reason_code: str
    owner: str = "agent"
    outcome: str | None = None
    draft: Draft = Draft()
    pending: str | None = None  # slot, address, prepaid or rto, while awaiting a yes
    address_check: str = "unchecked"  # unchecked, served, not_served or city_unknown (served)
    shipment_check: str = "unchecked"  # unchecked, allows_change, blocks_change or returned
    unclear_count: int = 0
    pincode_refusals: int = 0
    bad_pincode: bool = False  # this message gave a pincode that is not 6 digits
    allowed_actions: tuple[str, ...] = ("reattempt", "address", "prepaid", "rto")  # per brand (G2)
    outside_window_requests: int = 0
    outcome_repeated: bool = False  # the outcome was already repeated after closing
    confirmed: dict = field(default_factory=dict)  # action -> the body the TMS accepted


@dataclass(frozen=True)
class Reply:
    """A template and the values the decision produced. The caller adds brand, item and so on."""

    template: str
    params: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Action:
    kind: str  # check_pincode, check_shipment, write, opt_out, hand_off or new_case
    reason: str | None = None  # which write, or why the desk
    detail: str | None = None  # for the audit event


@dataclass(frozen=True)
class Decision:
    stage: str
    draft: Draft
    replies: tuple[Reply, ...] = ()
    action: Action | None = None
    owner: str = "agent"
    outcome: str | None = None
    unclear_count: int = 0  # 0 after any understood message
    pincode_refusals: int = 0
    outside_window_requests: int = 0


def patch_address(context: DecisionContext, parts: AddressParts) -> DecisionContext:
    """Add the parsed parts to the draft. A new pincode must be checked again."""
    supplied = {name: getattr(parts, name) for name in SHOWN_FIELDS if getattr(parts, name)}
    if parts.bad_pincode:  # the customer is changing the pincode, so the old one no longer stands
        supplied["pincode"] = None
    draft = replace(context.draft, action="address", **supplied)
    check = context.address_check
    if draft.pincode != context.draft.pincode:
        check = "unchecked"
        if context.draft.pincode and not parts.city:  # the city belonged to the old pincode
            draft = replace(draft, city=None)
    elif parts.city and check == "city_unknown":
        check = "served"  # their answer to "which city?"
    elif parts.city and parts.city != context.draft.city:
        check = "unchecked"  # a different city, unasked: compare it with the pincode again
    return replace(context, draft=draft, address_check=check, bad_pincode=parts.bad_pincode)


def decide(understanding: Understanding, context: DecisionContext) -> Decision:
    decision = _decide(understanding, context)
    wanted = decision.draft.action
    if decision.owner == "agent" and wanted and wanted not in context.allowed_actions:  # the brand does not offer it
        return _to_desk(context, "brand_not_allowed", draft=Draft())
    return decision


def _decide(understanding: Understanding, context: DecisionContext) -> Decision:
    if context.stage == "closed":
        return _closed(understanding, context)
    intent = understanding.intent
    if intent == "opt_out":
        return _result(context, "done_opt_out", stage="closed", outcome="opted_out", action=Action("opt_out"))
    if context.owner == "human":
        return _result(context)  # the desk has it: automation stays silent
    if intent in ("wants_human", "reports_fraud", "payment_failed"):
        return _to_desk(context, "asked_for_person" if intent == "wants_human" else
                        "fraud" if intent == "reports_fraud" else "payment_failed")
    if context.stage == "executing":
        if intent in REQUESTS:
            return _to_desk(context, "new_request_during_write", reply="write_unknown")
        return _result(context, "write_unknown")
    if intent in ("yes", "no"):
        if context.stage != "awaiting_confirmation" or context.pending is None:
            return _unclear(context)
        return _confirmed(context) if intent == "yes" else _result(context, "ask_change", stage="awaiting_customer")
    return HANDLERS[intent](understanding, context)


# ---- building a decision ----

def _stay(context: DecisionContext) -> str:
    return "awaiting_customer" if context.stage == "new" else context.stage


def _result(context: DecisionContext, *replies: str | Reply, **changes) -> Decision:
    """A decision that leaves everything as it is, except what is passed in."""
    values = dict(
        stage=_stay(context), draft=context.draft, owner=context.owner, outcome=context.outcome,
        pincode_refusals=context.pincode_refusals, outside_window_requests=context.outside_window_requests,
    )
    values.update(changes)
    return Decision(replies=tuple(Reply(r) if isinstance(r, str) else r for r in replies), **values)


def _to_desk(context: DecisionContext, reason: str, reply: str = "to_desk", **changes) -> Decision:
    return _result(context, reply, owner="human", action=Action("hand_off", reason), **changes)


# ---- yes ----

def _confirmed(context: DecisionContext) -> Decision:
    """Recheck the exact values just before writing them."""
    draft = context.draft
    if draft.action == "reattempt":
        fitted = fit_date(draft.date, draft.slot, context.now)
        if fitted.reason != "ok":  # midnight or the slot start has passed since we asked
            return _offer(context, replace(draft, date=fitted.date, slot=fitted.slot), fitted.reason)
    if draft.action == "address" and context.address_check != "served":
        return _address(context, draft)
    return _result(context, stage="executing", action=Action("write", draft.action))


# ---- delivery day and slot ----

def _remember(understanding: Understanding, context: DecisionContext) -> DecisionContext:
    """Keep a day or slot given along with another change. It is confirmed after that change, on its own yes."""
    day = wanted_date(understanding.day, context.now, understanding.day_of_month) if understanding.day != "none" else None
    slot = {"none": None, "any": "morning"}.get(understanding.slot, understanding.slot)
    draft = replace(context.draft, date=day or context.draft.date, slot=slot or context.draft.slot)
    return replace(context, draft=draft)


def _change_waiting(context: DecisionContext) -> bool:
    """An address or payment change the customer asked for and has not yet settled."""
    draft = context.draft
    if draft.action == "prepaid":
        return context.stage == "awaiting_confirmation"
    if draft.action != "address" or not any(getattr(draft, name) for name in ADDRESS_FIELDS):
        return False
    return context.stage == "awaiting_confirmation" or bool(_missing_address_question(draft)) \
        or context.address_check == "city_unknown"


def _reschedule(understanding: Understanding, context: DecisionContext) -> Decision:
    if _change_waiting(context):  # never drop it: remember the time and ask about the change again
        context = _remember(understanding, context)
        question, draft = _open_question(context)
        return _result(context, question, draft=draft)
    new_day = understanding.day != "none"
    day = wanted_date(understanding.day, context.now, understanding.day_of_month) if new_day else None
    slot = {"none": context.draft.slot, "any": "morning"}.get(understanding.slot, understanding.slot)
    draft = replace(context.draft, action="reattempt", date=day or context.draft.date, slot=slot)
    if new_day and day is None:  # "date" without a usable number
        return _result(context, "ask_day", draft=draft, stage="awaiting_customer")
    if draft.date is None:
        return _result(context, "ask_day" if slot else "ask_day_slot", draft=draft, stage="awaiting_customer")

    fitted = fit_date(draft.date, slot or "none", context.now)
    requests = context.outside_window_requests + (new_day and fitted.reason == "window")
    context = replace(context, outside_window_requests=requests)
    if requests >= 2 and new_day and fitted.reason == "window":
        return _to_desk(context, "outside_window", draft=draft)
    if slot is None:  # keep the wanted date: it is offered, with its reason, once the slot arrives
        sunday = fitted.reason == "sunday"  # a Sunday is said at once, not only after the slot
        question = Reply("sunday_ask_slot", {"date": fitted.date}) if sunday else "ask_slot"
        return _result(context, question, draft=draft, stage="awaiting_customer")
    return _offer(context, replace(draft, date=fitted.date, slot=fitted.slot), fitted.reason)


def _slot_question(draft: Draft, reason: str) -> Reply:
    return Reply(SLOT_REPLY[reason], {"date": draft.date, "slot": draft.slot})


def _offer(context: DecisionContext, draft: Draft, reason: str) -> Decision:
    return _result(context, _slot_question(draft, reason), draft=draft, stage="awaiting_confirmation")


# ---- address ----

def _fix_address(understanding: Understanding, context: DecisionContext) -> Decision:
    context = _remember(understanding, context)
    return _address(context, replace(context.draft, action="address"))


def _address(context: DecisionContext, draft: Draft) -> Decision:
    if draft.pincode and context.address_check == "not_served":
        refusals = context.pincode_refusals + 1
        reply = Reply("pincode_not_served", {"pincode": draft.pincode})
        changes = dict(draft=replace(draft, pincode=None, city=None), pincode_refusals=refusals)
        if refusals >= 2:
            return _to_desk(context, "pincode_refused", **changes)
        return _result(context, reply, stage="awaiting_customer", **changes)
    if question := _missing_address_question(draft):
        said = ("bad_pincode",) if context.bad_pincode and not draft.pincode else ()
        return _result(context, *said, question, draft=draft, stage="awaiting_customer")
    if context.address_check == "unchecked":
        return _result(context, draft=draft, stage="awaiting_customer", action=Action("check_pincode"))
    if context.address_check == "city_unknown" and not draft.city:
        return _result(context, "ask_city", draft=draft, stage="awaiting_customer")
    return _result(context, _address_question(draft), draft=draft, stage="awaiting_confirmation")


def _missing_address_question(draft: Draft) -> str | None:
    """One question: all three parts if we have nothing, else the first one missing."""
    missing = [name for name in ADDRESS_FIELDS if not getattr(draft, name)]
    if not missing:
        return None
    return "ask_address" if len(missing) == 3 else f"ask_{missing[0]}"


def _address_question(draft: Draft) -> Reply:
    return Reply("confirm_address", {name: getattr(draft, name) for name in SHOWN_FIELDS})


# ---- other requests ----

def _pay_online(understanding: Understanding, context: DecisionContext) -> Decision:
    context = _remember(understanding, context)
    draft = replace(context.draft, action="prepaid")
    return _result(context, "confirm_prepaid", draft=draft, stage="awaiting_confirmation")


def _return_order(understanding: Understanding, context: DecisionContext) -> Decision:
    reply = "confirm_not_ordered" if understanding.intent == "deny_order" else "confirm_return"
    return _result(context, reply, draft=replace(context.draft, action="rto"), stage="awaiting_confirmation")


def _wants_offer(understanding: Understanding, context: DecisionContext) -> Decision:
    if context.stage != "awaiting_confirmation":
        return _result(context, "no_offer")
    # Ask the confirmation again, so that a later "yes" answers it and not our refusal.
    question, draft = _open_question(context)
    return _result(context, "no_offer", question, draft=draft)


def _about_result(question: str, context: DecisionContext) -> Reply | None:
    """Answer "when?" or "which address?" from what the TMS accepted."""
    if not context.confirmed or question not in ("when", "where"):
        return None
    if question == "where":
        address = context.confirmed.get("address")
        return Reply("your_address", {name: address[name] for name in SHOWN_FIELDS}) if address \
            else Reply("address_unchanged")
    if "rto" in context.confirmed:
        return Reply("done_return")
    return _booking_reply(context.confirmed) or Reply("no_booking")


def _booking_reply(confirmed: dict) -> Reply | None:
    booked = confirmed.get("reattempt")
    return Reply("done_reattempt", {"date": date.fromisoformat(booked["date"]), "slot": booked["slot"]}) if booked else None


def _same_booking(understanding: Understanding, context: DecisionContext) -> Reply | None:
    """The reply to repeat if a "change" names the day and slot already booked."""
    booked = context.confirmed.get("reattempt")
    if understanding.intent != "reschedule" or not booked or (understanding.day, understanding.slot) == ("none", "none"):
        return None
    day = date.fromisoformat(booked["date"])
    if understanding.day != "none":
        day = wanted_date(understanding.day, context.now, understanding.day_of_month)
    slot = {"none": booked["slot"], "any": booked["slot"]}.get(understanding.slot, understanding.slot)
    return _booking_reply(context.confirmed) if (day and day.isoformat(), slot) == (booked["date"], booked["slot"]) else None


def _question(understanding: Understanding, context: DecisionContext) -> Decision:
    if about := _about_result(understanding.question, context):
        if context.stage == "awaiting_confirmation":
            question, draft = _open_question(context)
            return _result(context, about, question, draft=draft)
        return _result(context, about)
    why = f"why_{context.reason_code}" if context.reason_code in KNOWN_REASONS else "desk_contact"
    answer = {"what_order": "answer_order", "amount": "answer_order", "who_are_you": "opening",
              "why_failed": why}.get(understanding.question, "desk_contact")
    question, draft = _open_question(context)
    return _result(context, answer, question, draft=draft)


def _off_topic(understanding: Understanding, context: DecisionContext) -> Decision:
    question, draft = _open_question(context)
    return _result(context, "off_topic", question, draft=draft)


def _unclear(context: DecisionContext) -> Decision:
    count = context.unclear_count + 1
    if count >= 2:
        return _to_desk(context, "unclear", unclear_count=count)
    question, draft = _open_question(context)
    return _result(context, "unclear", question, draft=draft, unclear_count=count)


def _acknowledge(context: DecisionContext) -> Decision:
    """While a question is open, "thanks" answers nothing. With a booking and nothing asked, repeat the booking."""
    if context.stage != "awaiting_confirmation" and (booked := _booking_reply(context.confirmed)):
        return _result(context, booked)
    return _unclear(context)


def _abuse(understanding: Understanding, context: DecisionContext) -> Decision:
    return _result(context, "polite_close", stage="closed", outcome="closed_politely")


def carry_on(context: DecisionContext) -> Decision:
    """They do not want us to stop: repeat the question that was open. A closed case needs nothing."""
    if context.stage == "closed":
        return _result(context, stage="closed")
    question, draft = _open_question(context)
    return _result(context, question, draft=draft)


def _open_question(context: DecisionContext) -> tuple[Reply, Draft]:
    """The question the customer still has to answer."""
    draft = context.draft
    if context.stage == "awaiting_confirmation":
        if draft.action == "reattempt":
            fitted = fit_date(draft.date, draft.slot, context.now)
            draft = replace(draft, date=fitted.date, slot=fitted.slot)
            return _slot_question(draft, fitted.reason), draft
        if draft.action == "address":
            return _address_question(draft), draft
        return Reply("confirm_prepaid" if draft.action == "prepaid" else "confirm_return"), draft
    if draft.action == "address" and (missing := _missing_address_question(draft)):
        return Reply(missing), draft
    if draft.action == "address" and context.address_check == "city_unknown" and not draft.city:
        return Reply("ask_city"), draft
    if draft.action == "reattempt" and (draft.date or draft.slot):
        return Reply("ask_slot" if draft.date else "ask_day"), draft
    return Reply(FIRST_QUESTION.get(context.reason_code, "ask_day_slot")), draft


HANDLERS = {
    "reschedule": _reschedule,
    "fix_address": _fix_address,
    "pay_online": _pay_online,
    "deny_order": _return_order,
    "refuse": _return_order,
    "wants_offer": _wants_offer,
    "question": _question,
    "off_topic": _off_topic,
    "unclear": lambda understanding, context: _unclear(context),
    "acknowledge": lambda understanding, context: _acknowledge(context),
    "abuse": _abuse,
}


# ---- closed cases ----

def _outcome_reply(context: DecisionContext) -> Reply:
    draft = context.draft
    if context.outcome == "reattempt" and draft.date and draft.slot:
        return Reply("done_reattempt", {"date": draft.date, "slot": draft.slot})
    done = {"address": "done_address", "prepaid": "done_prepaid", "rto": "done_return"}
    return Reply(done.get(context.outcome, "desk_contact"))

def _closed(understanding: Understanding, context: DecisionContext) -> Decision:
    """A closed case never changes. A later request goes to a new, linked case or to the desk."""
    intent = understanding.intent
    if context.outcome == "opted_out":
        return _result(context)  # recorded, no reply
    if intent == "opt_out":
        return _result(context, "done_opt_out", action=Action("opt_out"))
    if intent == "acknowledge":  # repeat the outcome once, and give the desk nothing to do
        return _result(context) if context.outcome_repeated else _result(context, _outcome_reply(context))
    if intent == "no" and context.outcome in ("address", "prepaid"):
        return _result(context)  # no delivery day wanted: the saved change stands
    if intent == "question" and (about := _about_result(understanding.question, context)):
        return _result(context, about)
    if same := _same_booking(understanding, context):
        return _result(context, same)
    if context.outcome in REOPENABLE and intent in REQUESTS:
        if context.shipment_check == "unchecked":
            return _result(context, action=Action("check_shipment"))
        if context.shipment_check == "allows_change":
            return _result(context, action=Action("new_case"))
        if context.shipment_check == "returned":
            return _result(context, "being_returned", action=Action("hand_off", "returned", intent))
    return _result(context, "to_desk", action=Action("hand_off", "after_close", intent))
