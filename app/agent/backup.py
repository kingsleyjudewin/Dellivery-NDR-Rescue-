"""Word matching used only when the LLM fails (ARCHITECTURE.md, "One customer message").

It recognises a message with exactly one clear meaning and gives up on everything else. Its result
goes through the same rules as the model's, so nothing is written without the customer's yes.
"""
import re

from app.agent.address import VOCAB, has_phrase, phrases, words
from app.agent.privacy import local_language
from app.agent.rules import Understanding
from app.agent.understand import UNCLEAR

SIMPLE = ("pay_online", "refuse", "deny_order", "wants_offer", "abuse", "wants_human")


def recognise(text: str, confirming: bool) -> Understanding:
    """confirming: we have asked the customer to confirm something."""
    if confirming and (answer := _yes_or_no(text)):
        return _result(text, answer)
    asking = has_phrase(text, phrases("question_words"))
    found = [name for name in SIMPLE if has_phrase(text, phrases(name))]
    if "deny_order" in found and "refuse" in found:  # "I never ordered this, cancel it" is one meaning
        found.remove("refuse")
    day = _only([d for d in ("day_after_tomorrow", "in_3_days", "tomorrow", "today") if has_phrase(text, phrases(f"days.{d}"))])
    weekday = _only([d for d in VOCAB["weekdays"] if has_phrase(text, phrases(f"weekdays.{d}"))])
    slot = _only([s for s in VOCAB["slots"] if has_phrase(text, phrases(f"slots.{s}"))])
    if "?" in (day, weekday, slot) or (day and weekday):
        return UNCLEAR
    day = day or weekday
    if day or slot:
        found.append("reschedule")
    if len(found) != 1:
        return UNCLEAR
    intent = found[0]
    if asking and intent != "pay_online":  # "can I pay online?" is a request; other questions are not
        return UNCLEAR
    if intent in ("reschedule", "pay_online") and _negated(text, intent):
        return UNCLEAR
    if intent == "reschedule":
        return _result(text, intent, day or "none", slot or "none")
    return _result(text, intent)


def cautious(understanding: Understanding, text: str) -> Understanding:
    """A "return it" that also names a time may be a delivery request ("not my order, but bring it
    tomorrow"). A return cannot be undone by the next run, so ask again instead of offering one."""
    if understanding.intent not in ("deny_order", "refuse"):
        return understanding
    named = understanding.day != "none" or understanding.slot != "none" or any(
        has_phrase(text, phrases(group)) for group in
        [f"days.{d}" for d in VOCAB["days"]] + [f"weekdays.{d}" for d in VOCAB["weekdays"]] + [f"slots.{s}" for s in VOCAB["slots"]])
    return understanding.model_copy(update={"intent": "unclear"}) if named else understanding


def _negated(text: str, intent: str) -> bool:
    """A negation in the same clause as the request. "I had no cash. Can I pay online?" is not negated."""
    names = phrases("pay_online") if intent == "pay_online" else phrases("days", "weekdays", "slots")
    return any(has_phrase(clause, names) and has_phrase(clause, phrases("negation"))
               for clause in re.split(r"[.,;!?।]+", text))


def _only(found: list[str]) -> str:
    """The single match, "" for none, "?" for a contradiction."""
    if "day_after_tomorrow" in found:  # its words contain "tomorrow"
        found = [f for f in found if f != "tomorrow"]
    return "?" if len(found) > 1 else "".join(found)


def _yes_or_no(text: str) -> str | None:
    """Only when every word belongs to a listed yes (or no) phrase. "yes but morning" is not a yes."""
    said = set(words(text).split())
    for answer in ("yes", "no"):
        known = {word for phrase in phrases(answer) for word in words(phrase).split()}
        if said and said <= known:
            return answer
    return None


def _result(text: str, intent: str, day: str = "none", slot: str = "none") -> Understanding:
    return Understanding(intent=intent, day=day, day_of_month=None, slot=slot, question="none",
                         language=local_language(text), abusive=False)
