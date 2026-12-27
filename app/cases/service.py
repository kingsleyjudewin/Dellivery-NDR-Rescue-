"""The order of steps for a conversation (ARCHITECTURE.md). No business rules and no SQL here.

The evaluation endpoints, the chat page and the tests all come through start_case and handle_message.
"""
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime

from psycopg import errors

from app import logs
from app.agent import backup, brands, cities, optout, privacy, replies
from app.agent.understand import UNCLEAR
from app.agent.rules import Decision, DecisionContext, Draft, FIRST_QUESTION, KNOWN_REASONS, Reply, Understanding, decide, patch_address, carry_on
from app.cases import store
from app.crypto import Crypto
from app.tms import verify
from app.tms.verify import returned
from app.tms.client import TmsClient, TmsError
from app.tms.writer import RETURNED, ReturnHeld, Unsettled, Writer

log = logging.getLogger("app.cases")

CITY_LANGUAGE = {"chennai": "ta", "coimbatore": "ta", "bengaluru": "en", "hyderabad": "en", "pune": "en",
                 "delhi": "hi", "jaipur": "hi", "lucknow": "hi", "mumbai": "hi", "patna": "hi"}  # 01
ADDRESS_QUESTIONS = {"ask_address": "address", "ask_line1": "line1", "ask_landmark": "landmark",
                     "ask_pincode": "pincode", "pincode_not_served": "pincode", "ask_city": "city",
                     "ask_day_slot": "day", "ask_stop": "stop"}
CONFIRMING = {"reattempt": "slot", "address": "address", "prepaid": "prepaid", "rto": "rto"}
DONE = {"reattempt": "done_reattempt", "address": "done_address", "prepaid": "done_prepaid", "rto": "done_return"}
CORRECTABLE = {"address": ("NOT_SERVICEABLE", "BAD_PINCODE"), "reattempt": ("SUNDAY", "BAD_DATE", "BAD_SLOT")}
AFTER_MODEL_SECONDS = 4  # of the request's budget, kept back for the TMS and the reply


class NotFound(Exception):
    pass


@dataclass
class Service:
    pool: object
    crypto: Crypto
    writer: Writer
    tms_for: Callable[[str], Awaitable[TmsClient]]  # tenant id -> client with that tenant's key
    understand: Callable[..., Awaitable[Understanding]]
    now: Callable[[], datetime]  # timezone-aware
    desk_contact: str
    background: Callable[[str], Awaitable[TmsClient]] | None = None  # like tms_for, for the worker
    second: Callable[..., Awaitable[Understanding]] | None = None  # another provider's model, if a key is set

    # ---- starting ----

    async def start_case(self, tenant_id: str, awb: str, deadline: float) -> tuple[str, list[str]]:
        tms = await self.tms_for(tenant_id)
        ndr = await tms.get_ndr(awb, deadline)
        if ndr is None:
            raise NotFound()
        return await self._open(tenant_id, ndr, tms, deadline)

    async def contact(self, tenant_id: str, ndr: dict) -> None:
        """First message for an NDR the worker found."""
        tms = await (self.background or self.tms_for)(tenant_id)
        await self._open(tenant_id, ndr, tms, deadline_in(10))

    async def _open(self, tenant_id: str, ndr: dict, tms: TmsClient, deadline: float) -> tuple[str, list[str]]:
        customer = ndr.get("customer") or {}
        pii = {"name": customer.get("name"), "phone": customer.get("phone"),
               "line1": (ndr.get("address") or {}).get("line1")}
        language = customer.get("preferred_language")
        if language not in replies.LANGUAGES:
            language = CITY_LANGUAGE.get(str((ndr.get("address") or {}).get("city", "")).lower(), "en")
        brand = brands.of(ndr.get("brand"))
        language = brand.language(language)
        known = ndr["reason_code"] in KNOWN_REASONS
        question = FIRST_QUESTION.get(ndr["reason_code"], "ask_day_slot")
        opening = [(brand.opening, replies.render(brand.opening, language, {"brand": ndr.get("brand", "")})),
                   (question, replies.render(question, language))]
        handoff = None if known else "unknown_reason"
        if returned(await tms.get_shipment(ndr["awb"], deadline)) or await store.return_held(self.pool, tenant_id, ndr["awb"]):
            opening = [("being_returned", replies.render("being_returned", language))]
            handoff = "returned"
        case_id, messages = await store.start(
            self.pool, tenant_id, ndr, phone_hash=self.crypto.phone_hash(customer.get("phone") or ""),
            pii_enc=self.crypto.encrypt(pii), language=language, opening=opening,
            handoff=handoff)
        return str(case_id), messages

    # ---- work the worker finishes ----

    async def settle(self, case: dict, write: dict | None) -> None:
        """A write finished after its request ended: tell the customer and close, or hand to the desk."""
        if write and write.get("last_error") == RETURNED:
            return await self._being_returned(case, None, case["draft"])
        if write and write["status"] in ("acknowledged", "verified"):
            action = write["action"]
            params = {"date": date.fromisoformat(write["body"]["date"]), "slot": write["body"]["slot"]} \
                if action == "reattempt" else {}
            wanted = case["draft"]
            draft = Draft(action=action, slot=wanted.get("slot"),
                          date=date.fromisoformat(wanted["date"]) if wanted.get("date") else None)
            await self._changed(case, None, Reply(DONE[action], params), draft, wanted, deadline_in(10))
        else:
            reason = "write_rejected" if write and write["status"] == "rejected" else "write_review"
            await self._finish(case, None, [Reply("to_desk")], case["draft"], stage="executing", handoff=reason)

    # ---- one customer message ----

    async def handle_message(self, case_id: str, text: str, deadline: float, client_id: str | None = None,
                             message_id: int | None = None) -> list[str]:
        """message_id: the text is already saved (a call saves each phrase as it is heard)."""
        case = await store.newest(self.pool, case_id)
        if case is None:
            raise NotFound()
        if message_id is None:
            message_id = await store.save_customer_message(self.pool, case, text, client_id)
        quick = privacy.prepare(text, privacy.Case(case["reason_code"])).understanding
        if quick and quick.intent == "opt_out":
            return await self.opt_out(case, message_id, deadline)  # no lease: STOP never waits
        first = await store.first_in_chain(self.pool, case["id"])
        token = await store.lease(self.pool, first, deadline)
        if token is None:
            log.warning("case=%s still busy at the deadline", case["id"])
            return []
        try:
            earlier = await store.answered(self.pool, message_id)
            if earlier is not None:  # the same message sent twice
                return earlier
            case = await store.newest(self.pool, case["id"])  # it may have changed while we waited
            return await self._process(case, message_id, text, deadline)
        finally:
            await store.release(self.pool, first, token)

    async def _process(self, case, message_id, text, deadline) -> list[str]:
        if await store.is_opted_out(self.pool, case):
            return []  # recorded; the agent stays silent
        if case["owner"] == "human" and case["stage"] != "closed":
            if case["handoff_reason"] == "no_reply" and await store.return_to_agent(self.pool, case):
                case = await store.newest(self.pool, case["id"])
            else:
                return await self._waiting(case, message_id)
        prepared = await self._prepare(case, text)
        if prepared.ask_stop:
            return await self._finish(case, message_id, [Reply("ask_stop")], case["draft"],
                                      stage="closed" if case["stage"] == "closed" else _stay_at(case))
        keeping = await store.last_question(self.pool, case["id"]) == "ask_stop"
        understanding, path = prepared.understanding, "rules"
        if understanding is None:
            understanding, path = await self._ask_model(case, prepared.masked, deadline)
            understanding = backup.cautious(understanding, prepared.masked)
            if understanding.intent == "opt_out" and optout.classify(text) == "never":
                understanding = backup.recognise(prepared.masked, case["stage"] == "awaiting_confirmation")
        await store.save_understanding(self.pool, case["id"], message_id, understanding.model_dump() | {"path": path})
        spoken = brands.of(case["brand"]).language(understanding.language, otherwise=case["language"])
        if understanding.language != "unknown" and spoken != case["language"]:
            await store.set_language(self.pool, case["id"], spoken)
            case["language"] = spoken
        if understanding.intent == "opt_out":
            return await self.opt_out(case, message_id, deadline)
        if keeping and understanding.intent == "no":
            case["address_check"] = case["draft"].get("address_check", "unchecked")
            return await self._carry_out(case, message_id, carry_on(await self._context(case)), False, deadline)
        case, decision, tms_failed = await self._decide(case, understanding, prepared.address, deadline)
        return await self._carry_out(case, message_id, decision, tms_failed, deadline)

    async def _waiting(self, case, message_id) -> list[str]:
        """At the desk: the customer hears once that the team will help. Nothing once an operator holds it."""
        if case["operator"] is not None:
            return []
        messages = self.render(case, [Reply("to_desk")])
        sent = await store.tell_once(self.pool, case, message_id, messages)
        return [body for _, body in messages] if sent else []

    async def _ask_model(self, case, masked, deadline) -> tuple[Understanding, str]:
        """The model, then the second model if there is one, and only then the word-matching backup."""
        question = await store.last_question(self.pool, case["id"])
        for ask, path in ((self.understand, "llm"), (self.second, "groq")):
            if ask is None:
                continue
            understanding = await ask(masked=masked, reason_code=case["reason_code"], case_id=case["id"],
                                      last_question=question, deadline=deadline - AFTER_MODEL_SECONDS)
            if understanding is not UNCLEAR:
                return understanding, path
        return backup.recognise(masked, case["stage"] == "awaiting_confirmation"), "backup"

    async def _prepare(self, case, text) -> privacy.Prepared:
        pii = self.crypto.decrypt(case["pii_enc"]) if case["pii_enc"] else {}
        asked = ADDRESS_QUESTIONS.get(await store.last_question(self.pool, case["id"]))
        pending = CONFIRMING.get(case["draft"].get("action")) if case["stage"] == "awaiting_confirmation" else None
        stop_asked = await store.stop_asked(self.pool, case)
        confirmed = await store.confirmed(self.pool, case)
        places = tuple(part for source in (case["draft"], confirmed.get("address", {}))
                       for part in (source.get("line1"), source.get("landmark")) if part)
        prepared = privacy.prepare(text, privacy.Case(
            case["reason_code"], stop_asked=stop_asked, pending=pending, asked=asked, draft_action=case["draft"].get("action"),
            address_confirmed=await store.address_confirmed(self.pool, case), closed=case["stage"] == "closed",
            customer_name=pii.get("name"), line1=pii.get("line1"),
            settled=bool(confirmed), places=places))
        typed = (prepared.address.line1, prepared.address.landmark) if prepared.address else ()
        logs.hold(*places, *typed)
        return prepared

    async def _context(self, case) -> DecisionContext:
        saved = case["draft"]
        draft = Draft(**{name: saved.get(name) for name in ("action", "slot", "line1", "landmark", "pincode", "city")},
                      date=date.fromisoformat(saved["date"]) if saved.get("date") else None)
        check = saved.get("address_check", "unchecked")
        if draft.action == "address" and check == "served" and not draft.city:  # saved before cities were kept
            check = "unchecked"
        closed = case["stage"] == "closed"
        return DecisionContext(
            allowed_actions=brands.of(case["brand"]).actions, now=self.now(), stage=case["stage"], reason_code=case["reason_code"], owner=case["owner"],
            outcome=case["outcome"], draft=draft,
            pending=CONFIRMING.get(draft.action) if case["stage"] == "awaiting_confirmation" else None,
            address_check=check, unclear_count=case["unclear_count"],
            pincode_refusals=saved.get("pincode_refusals", 0),
            outside_window_requests=saved.get("outside_window_requests", 0),
            outcome_repeated=closed and await store.outcome_repeated(self.pool, case),
            confirmed=await store.confirmed(self.pool, case))

    async def _decide(self, case, understanding, address, deadline) -> tuple[dict, Decision, bool]:
        """Call the rules, fetching what they ask for. Returns the case decided on (it may be a new, linked one)."""
        context = await self._context(case)
        if address and understanding.intent == "fix_address" and context.stage != "closed":
            context = patch_address(context, address)
        while True:
            decision = decide(understanding, context)
            kind = decision.action.kind if decision.action else None
            try:
                if kind == "check_pincode":
                    tms = await self.tms_for(case["tenant_id"])
                    pincode = decision.draft.pincode
                    served = await tms.get_pincode(pincode, deadline)
                    city = cities.of(pincode, tms.city_of(pincode), decision.draft.city, case["record_pincode"],
                                     case["city"]) if served else None
                    check = "not_served" if not served else "served" if city else "city_unknown"
                    context = replace(context, draft=replace(decision.draft, city=city), address_check=check)
                    await store.note(self.pool, case["id"], "information_checked", {"pincode_served": served})
                elif kind == "check_shipment":
                    tms = await self.tms_for(case["tenant_id"])
                    shipment = await tms.get_shipment(case["awb"], deadline)
                    allowed = shipment is not None and verify.allows_change(shipment)
                    check = "allows_change" if allowed else "returned" if returned(shipment) else "blocks_change"
                    context = replace(context, shipment_check=check)
                    await store.note(self.pool, case["id"], "information_checked", {"allows_change": allowed})
                elif kind == "new_case":
                    case = await store.open_linked(self.pool, case)
                    context = await self._context(case)
                    booked = context.confirmed.get("reattempt")
                    if booked and understanding.intent == "reschedule":  # keep what was not changed
                        context = replace(context, draft=Draft(action="reattempt", slot=booked["slot"],
                                                               date=date.fromisoformat(booked["date"])))
                    if address and understanding.intent == "fix_address":
                        context = patch_address(context, address)
                else:
                    case["address_check"] = context.address_check
                    return case, decision, False
            except TmsError:
                return case, decision, True

    async def _carry_out(self, case, message_id, decision, tms_failed, deadline) -> list[str]:
        action = decision.action
        saved = _saved_draft(decision, case.get("address_check", "unchecked"))
        if tms_failed:  # we could not check what the customer asked for, so a person takes it
            decision = replace(decision, replies=(Reply("to_desk"),), owner="human")
            action = None
            handoff = "tms_unavailable"
        else:
            handoff = action.reason if action and action.kind == "hand_off" else None
        if case["stage"] == "closed" and handoff:
            messages = self.render(case, decision.replies)
            await store.linked_to_desk(self.pool, case, message_id, messages, handoff)
            return [body for _, body in messages]
        if action and action.kind == "write":
            return await self._write(case, message_id, decision, saved, deadline)
        messages = self.render(case, decision.replies)
        sent = await store.send_guarded(
            self.pool, case, message_id, messages, stage=decision.stage, outcome=decision.outcome, draft=saved,
            unclear_count=decision.unclear_count, handoff=handoff)
        return [body for _, body in messages] if sent else []

    async def _write(self, case, message_id, decision, saved, deadline) -> list[str]:
        draft = decision.draft
        action = draft.action
        try:
            begun = await store.begin_write(self.pool, case, action=action, body=_body(case, draft), draft=saved)
        except ReturnHeld:
            return await self._being_returned(case, message_id, saved)
        except (errors.UniqueViolation, Unsettled):  # an earlier change is still unsettled
            return await self._finish(case, message_id, [Reply("write_unknown")], saved,
                                      stage=case["stage"], handoff="booking_unsettled")
        if begun is None:
            return []
        write_id, case["version"] = begun
        case["stage"] = "executing"
        result = await self.writer.run(await self.tms_for(case["tenant_id"]), write_id, deadline)
        if result.status in ("acknowledged", "verified"):
            done = Reply(DONE[action], {"date": draft.date, "slot": draft.slot} if action == "reattempt" else {})
            return await self._changed(case, message_id, done, draft, saved, deadline)
        if result.error == RETURNED:
            return await self._being_returned(case, message_id, saved)
        if result.status in ("pending", "unknown"):
            return await self._finish(case, message_id, [Reply("write_unknown")], saved, stage="executing")
        if result.status == "rejected" and result.error in CORRECTABLE.get(action, ()):
            if action == "address":
                reply = Reply("pincode_not_served", {"pincode": draft.pincode})
                saved = saved | {"pincode": None, "address_check": "unchecked"}
            else:
                reply = Reply("ask_day_slot")
            return await self._finish(case, message_id, [reply], saved, stage="awaiting_customer")
        reason = "write_rejected" if result.status == "rejected" else "write_review"
        return await self._finish(case, message_id, [Reply("to_desk")], saved, stage="executing", handoff=reason)

    async def _changed(self, case, message_id, done, draft, saved, deadline) -> list[str]:
        """The TMS accepted the change: say so, then ask for whatever comes next."""
        action = draft.action
        asked_for_time = action in ("address", "prepaid") and bool(draft.date or draft.slot)
        said = [done] if asked_for_time else [done, *await self._next_step(case, action, deadline)]
        sent = await self._finish(case, message_id, said, saved, stage="closed", outcome=action)
        if not sent or not asked_for_time or await store.return_held(self.pool, case["tenant_id"], case["awb"]):
            return sent
        return sent + await self._offer_remembered(case, message_id, draft)

    async def _offer_remembered(self, case, message_id, wanted: Draft) -> list[str]:
        """The time asked for with the change, on a linked case: it is booked only on its own yes."""
        linked = await store.open_linked(self.pool, await store.newest(self.pool, case["id"]))
        context = replace(await self._context(linked),
                          draft=Draft(action="reattempt", date=wanted.date, slot=wanted.slot))
        decision = decide(Understanding(intent="reschedule", day="none", day_of_month=None, slot="none",
                                        question="none", language="unknown", abusive=False), context)
        return await self._carry_out(linked, message_id, decision, False, 0)

    async def _next_step(self, case, action, deadline) -> list[Reply]:
        """After an address or payment change, ask which day if no delivery is booked.

        The change is already saved and the case closes with it, so silence costs nothing: no reminder
        and no desk case. An answer opens a linked case, and nothing is booked without its own yes.
        """
        if action not in ("address", "prepaid") or await store.return_held(self.pool, case["tenant_id"], case["awb"]):
            return []
        try:
            shipment = await (await self.tms_for(case["tenant_id"])).get_shipment(case["awb"], deadline)
        except TmsError:
            return []  # not knowing whether one is booked, do not offer another
        booked = shipment is None or shipment.get("next_attempt") or returned(shipment)
        return [] if booked else [Reply("ask_day_slot")]

    async def _being_returned(self, case, message_id, draft) -> list[str]:
        return await self._finish(case, message_id, [Reply("being_returned")], draft, stage="executing",
                                  handoff="returned")

    async def _finish(self, case, message_id, wanted, draft, *, stage, outcome=None, handoff=None) -> list[str]:
        messages = self.render(case, wanted)
        sent = await store.send_guarded(self.pool, case, message_id, messages, stage=stage, outcome=outcome,
                                        draft=draft, handoff=handoff)
        return [body for _, body in messages] if sent else []

    async def opt_out(self, case, message_id, deadline) -> list[str]:
        confirmation = replies.render("done_opt_out", case["language"])
        write_id = await store.opt_out(self.pool, case, message_id, confirmation)
        if write_id is None:  # already opted out: no second reply
            return []
        try:  # suppression is committed; the customer is answered whatever the TMS does
            await self.writer.run(await self.tms_for(case["tenant_id"]), write_id, deadline)
        except TmsError:
            log.warning("case=%s opt-out not yet synced", case["id"])
        return [confirmation]

    def render(self, case, wanted) -> list[tuple[str, str]]:
        amount = case["cod_amount"]
        known = {"brand": case["brand"], "item": case["item_name"], "desk_contact": self.desk_contact,
                 "amount": "" if amount is None else f"{amount:.2f}".removesuffix(".00")}
        out = []
        for reply in wanted:
            values = known | reply.params
            params = {name: values[name] for name in replies.PLACEHOLDERS[reply.template]}
            out.append((reply.template, replies.render(reply.template, case["language"], params)))
        return out


def _saved_draft(decision: Decision, address_check: str) -> dict:
    """The draft as stored, with the counters the rules need next time."""
    draft = asdict(decision.draft)
    draft["date"] = draft["date"].isoformat() if draft["date"] else None
    return draft | {"address_check": address_check, "pincode_refusals": decision.pincode_refusals,
                    "outside_window_requests": decision.outside_window_requests}


def _body(case: dict, draft: Draft) -> dict:
    """The exact TMS request for each action."""
    if draft.action == "reattempt":
        return {"date": draft.date.isoformat(), "slot": draft.slot}
    if draft.action == "address":
        return {"line1": draft.line1, "landmark": draft.landmark, "city": draft.city, "pincode": draft.pincode}
    if draft.action == "prepaid":
        return {"mode": "prepaid"}
    return {"reason": "customer request"}


def _stay_at(case: dict) -> str:
    return "awaiting_customer" if case["stage"] == "new" else case["stage"]


def deadline_in(seconds: float) -> float:
    return time.monotonic() + seconds
