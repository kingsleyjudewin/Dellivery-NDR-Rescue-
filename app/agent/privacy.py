"""Decides what is handled on this server and what may be sent to the LLM.

Steps: docs/architecture/05_AGENT.md, "Privacy gate". This lowers the risk of personal data
reaching the LLM. It does not remove it: see "Limits of redaction" there.
"""
import re
from dataclasses import dataclass

from app.agent import cities, optout, private
from app.agent.address import (VOCAB, AddressParts, has_address_signal, has_phrase, is_phrase, normalise,
                               made_of, parse_address, phrases)
from app.agent.rules import Understanding

SINGLE_FIELDS = ("line1", "landmark", "pincode", "city")
CONTROL_PHRASES = ("wants_human", "wants_offer", "refuse")
TIMING = ("days", "weekdays", "slots")
NON_ADDRESS_CUES = (*TIMING, "refuse", "wants_offer", "abuse", "question_words", "wants_human", "payment_words", "acknowledge")

# 7 or more digits, however they are spaced: every phone number format, with or without +91.
LONG_NUMBER = re.compile(r"(?:\(?\+\s*)?\d(?:[\s\-.()]*\d){6,}")
HANDLE = re.compile(r"\S+@\S+")  # email addresses and UPI ids
DIGIT_RUN = re.compile(r"\d{4,}")


def hide_numbers(text: str) -> str:
    """For the reviewer login: anything long enough to be a phone number."""
    return LONG_NUMBER.sub("[number]", text)


@dataclass(frozen=True)
class Case:
    """What the gate needs to know about the conversation."""

    reason_code: str
    pending: str | None = None       # what we asked the customer to confirm
    asked: str | None = None         # line1, landmark, pincode, address for all three, day, or stop
    stop_asked: bool = False         # "should we stop?" has been asked; it is asked once
    draft_action: str | None = None
    address_confirmed: bool = False
    closed: bool = False
    customer_name: str | None = None
    line1: str | None = None         # the address on record
    places: tuple[str, ...] = ()     # other address parts we hold: drafted or confirmed line and landmark
    settled: bool = False            # something has been confirmed and accepted

    @property
    def collecting_address(self) -> bool:
        issue = self.reason_code == "ADDRESS_ISSUE" and not self.address_confirmed
        return issue or self.asked in (*SINGLE_FIELDS, "address") or self.draft_action == "address"


@dataclass(frozen=True)
class Prepared:
    """Either a result worked out here, or masked text for the LLM. Never both."""

    understanding: Understanding | None = None
    address: AddressParts | None = None
    masked: str | None = None
    ask_stop: bool = False    # unclear whether they want us to stop: ask, do nothing else


def prepare(text: str, case: Case) -> Prepared:
    found = _prepare(text, case)
    if found.masked is None:
        return found
    said = normalise(text)
    if private.names_a_place(said):  # part of an address: it stays here, and the address is asked for
        return _ask_locally(said, case)
    return found


def _ask_locally(text: str, case: Case) -> Prepared:
    for intent in CONTROL_PHRASES:
        if has_phrase(text, phrases(intent)):
            return _local(text, intent)
    parts = parse_address(text)
    return _local(text, "fix_address", *_day_and_slot(text), address=parts)


def _prepare(text: str, case: Case) -> Prepared:
    text = normalise(text)
    verdict = optout.classify(text)
    if verdict == "yes" or (case.asked == "stop" and made_of(text, [*phrases("yes"), "stop"])):
        return _local(text, "opt_out")
    if verdict == "ask" and not case.stop_asked:
        return Prepared(ask_stop=True)
    if case.asked == "stop" and made_of(text, phrases("no")):
        return _local(text, "no")
    for answer in ("yes", "no"):
        if is_phrase(text, phrases(answer)):
            if case.pending:
                return _local(text, answer)
            declined = case.asked == "day"  # "no" to "which day?" leaves the change as it is
            return _local(text, "acknowledge" if case.closed and (answer == "yes" or declined) else "unclear")
    if case.pending:  # several yes phrases together, such as "haan ji sahi hai", are still a yes
        for answer in ("yes", "no"):
            if made_of(text, phrases(answer)):
                return _local(text, answer)
    if is_phrase(text, phrases("acknowledge")):
        return _local(text, "acknowledge")
    if case.settled and not re.search(r"\d", text):
        for group, question in (("ask_when", "when"), ("ask_where", "where")):
            if has_phrase(text, phrases(group)):
                return _local(text, "question", question=question)
    if _is_calendar_date(text):
        return Prepared(masked=mask(text, case))
    if case.collecting_address:
        return _while_collecting(text, case)
    if has_address_signal(text):
        return Prepared(masked=mask(text, case)) if _is_about_timing(text) else _read_locally(text, case)
    if _looks_listed(text) and not has_phrase(text, phrases(*NON_ADDRESS_CUES)):
        return _local(text, "unclear")  # may be an address written without any word we know: ask
    return Prepared(masked=mask(text, case))


def _looks_listed(text: str) -> bool:
    """Two or more short fragments between commas, as an address is written. A sentence has longer parts,
    and a leading "yes" or "ok" is not a fragment of an address."""
    parts = [p for p in text.split(",") if p.strip() and not made_of(p, phrases("yes", "no", "acknowledge"))]
    return len(parts) >= 2 and all(len(p.split()) <= 3 for p in parts)


def _is_calendar_date(text: str) -> bool:
    """A number beside a month name or date word, with nothing that looks like an address."""
    if not re.search(r"\d", text) or has_address_signal(text):
        return False
    return has_phrase(text, phrases("months", "date_words"))


def _is_about_timing(text: str) -> bool:
    """A day or slot word, but no house line and no pincode: the message is not an address."""
    parts = parse_address(text)
    return has_phrase(text, phrases(*TIMING)) and not (parts.line1 or parts.pincode or parts.bad_pincode)


def _while_collecting(text: str, case: Case) -> Prepared:
    if re.search(r"\d", text):  # digits never leave while an address is being collected
        return _read_locally(text, case)
    if city := cities.known(text):
        return _local(text, "fix_address", address=AddressParts(city=city))
    if has_phrase(text, phrases("address_words")):
        return Prepared(masked=mask(text, case)) if _is_about_timing(text) else _read_locally(text, case)
    if has_phrase(text, phrases(*NON_ADDRESS_CUES)):
        return Prepared(masked=mask(text, case))
    if case.asked in SINGLE_FIELDS:
        return _field_answer(text, case.asked)
    return _local(text, "unclear")


def _read_locally(text: str, case: Case) -> Prepared:
    for intent in CONTROL_PHRASES:
        if has_phrase(text, phrases(intent)):
            return _local(text, intent)
    parts = parse_address(text)
    if case.asked in ("address", "pincode", "landmark") and re.fullmatch(r"[\d\s\-]{4,}", text) and not parts.pincode:
        parts = AddressParts(bad_pincode=True)  # only digits, and not 6 of them: a mistyped pincode, not a place
    day, slot = _day_and_slot(text)
    whole_text_answers = case.asked in ("line1", "landmark") and not (parts.pincode or parts.bad_pincode or parts.landmark)
    if whole_text_answers and (day, slot) == ("none", "none"):
        return _field_answer(text, case.asked)
    if parts.found:  # an address, and perhaps a time in the same message: keep both
        when = _day_and_slot(parts.timing)
        if when == ("none", "none") and _day_and_slot(text)[0] != "none":
            when = _day_and_slot(text)
        return _local(text, "fix_address", *when, address=parts)
    if (day, slot) != ("none", "none"):
        return _local(text, "reschedule", day=day, slot=slot)
    if has_phrase(text, phrases("address_words")):
        return _local(text, "fix_address", address=parts)
    if case.asked in SINGLE_FIELDS:
        return _field_answer(text, case.asked)
    return _local(text, "unclear")


def _field_answer(text: str, field: str) -> Prepared:
    """We asked for one part, so the message is that part. A pincode must still be 6 digits."""
    if field == "city" and not (len(text.split()) <= 3 and not re.search(r"[?\d]", text)):
        return _local(text, "unclear")
    parts = AddressParts(bad_pincode=True) if field == "pincode" else AddressParts(**{field: text})
    return _local(text, "fix_address", address=parts)


def _day_and_slot(text: str) -> tuple[str, str]:
    days = ["day_after_tomorrow", "in_3_days", "tomorrow", "today"]  # longest first
    day = next((d for d in days if has_phrase(text, phrases(f"days.{d}"))), None)
    day = day or next((d for d in VOCAB["weekdays"] if has_phrase(text, phrases(f"weekdays.{d}"))), "none")
    slot = next((s for s in VOCAB["slots"] if has_phrase(text, phrases(f"slots.{s}"))), "none")
    return day, slot


def _local(text: str, intent: str, day: str = "none", slot: str = "none", address: AddressParts | None = None,
           question: str = "none") -> Prepared:
    language = local_language(text)
    result = Understanding(intent=intent, day=day, day_of_month=None, slot=slot, question=question,
                           language=language, abusive=False)
    return Prepared(understanding=result, address=address)


def local_language(text: str) -> str:
    """"unknown" keeps the conversation's language: a bare number or "STOP" says nothing about it."""
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    for language in ("hinglish", "ta"):  # one such word is enough
        if has_phrase(text, phrases(f"language_words.{language}")):
            return language
    english = sum(has_phrase(text, [word]) for word in phrases("language_words.en"))
    return "en" if english >= 2 else "unknown"  # "yes" alone is used in every language


def mask(text: str, case: Case) -> str:
    text = HANDLE.sub("[email]", text)
    text = LONG_NUMBER.sub("[number]", text)
    text = DIGIT_RUN.sub("[number]", text)
    return private.mask(text, case.customer_name, case.line1, *case.places)
