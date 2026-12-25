import pytest

from app.agent.backup import recognise
from app.agent.understand import UNCLEAR


@pytest.mark.parametrize("text, intent, day, slot", [
    ("please come tomorrow morning", "reschedule", "tomorrow", "morning"),
    ("day after tomorrow evening", "reschedule", "day_after_tomorrow", "evening"),
    ("कल शाम को आइए", "reschedule", "tomorrow", "evening"),
    ("friday ko dopahar mein bhejo", "reschedule", "fri", "afternoon"),
    ("நாளை காலை வாங்க", "reschedule", "tomorrow", "morning"),
    ("can I pay online", "pay_online", "none", "none"),
    ("I had no cash. Can I pay online?", "pay_online", "none", "none"),
    ("I was not home, please come tomorrow evening", "reschedule", "tomorrow", "evening"),
    ("mujhe nahi chahiye", "refuse", "none", "none"),
    ("I never ordered this, cancel it", "deny_order", "none", "none"),
    ("give me a discount", "wants_offer", "none", "none"),
    ("you useless people", "abuse", "none", "none"),
])
def test_one_clear_meaning_is_recognised(text, intent, day, slot):
    got = recognise(text, confirming=False)
    assert (got.intent, got.day, got.slot) == (intent, day, slot)


@pytest.mark.parametrize("text", [
    "not tomorrow", "kal nahi aana", "kal nahi, parso", "I cannot pay online", "நாளை வேண்டாம்", "tomorrow or friday", "morning or evening is fine",
    "give me a discount or I will refuse, return it", "you idiots, come tomorrow", "will you come tomorrow, when?",
    "maybe later", "yes but in the morning please",
])
def test_two_meanings_or_a_doubt_is_unclear(text):
    got = recognise(text, confirming=True)
    assert got == UNCLEAR or (got.intent, got.slot) == ("reschedule", "morning") and text.startswith("yes but")


def test_yes_and_no_only_answer_a_question_we_asked():
    assert recognise("haan sahi hai theek hai", confirming=True).intent == "yes"
    assert recognise("no that is wrong", confirming=True).intent == "no"
    assert recognise("haan sahi hai theek hai", confirming=False) == UNCLEAR
