"""A Sunday is refused at once, with the next day, and a pincode of the wrong length is named as such."""
from datetime import date, datetime

import pytest

from app.agent import privacy, replies
from app.agent.address import parse_address
from app.agent.dates import IST
from app.agent.rules import decide, patch_address
from tests.test_rules import case, names, said

SATURDAY = datetime(2027, 1, 2, 8, tzinfo=IST)


@pytest.mark.parametrize("day", ["sun", "tomorrow"])
def test_a_sunday_without_a_slot_is_refused_at_once_with_the_next_day(day):
    got = decide(said("reschedule", day=day), case(now=SATURDAY))
    assert names(got) == ["sunday_ask_slot"]
    assert got.replies[0].params == {"date": date(2027, 1, 4)}
    for language in replies.LANGUAGES:
        assert "4" in replies.render("sunday_ask_slot", language, got.replies[0].params)


def test_the_tamil_sunday_reply_is_the_reviewed_wording():
    assert replies.render("sunday_ask_slot", "ta", {"date": date(2027, 1, 4)}) == (
        "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. அடுத்த டெலிவரி நாள் திங்கள் 4 ஜனவரி. காலை, மதியம் அல்லது மாலை?")


def test_an_ordinary_day_without_a_slot_asks_only_for_the_slot():
    assert names(decide(said("reschedule", day="in_3_days"), case(now=SATURDAY))) == ["ask_slot"]


@pytest.mark.parametrize("text", ["80001", "8000", "80000123", "pincode 8000", "pin code is 80001", "पिनकोड 8000",
                                  "பின்கோடு 8000"])
@pytest.mark.parametrize("asked", ["address", "pincode"])
def test_a_wrong_length_pincode_is_never_kept_as_part_of_the_address(text, asked):
    parts = privacy.prepare(text, privacy.Case("ADDRESS_ISSUE", asked=asked)).address
    assert parts.bad_pincode and not (parts.line1 or parts.landmark or parts.pincode), parts


def test_a_wrong_length_pincode_inside_an_address_is_taken_out():
    parts = parse_address("Flat 9, Rose Road, near park, pincode 8000")
    assert (parts.line1, parts.landmark, parts.bad_pincode) == ("Flat 9, Rose Road", "park", True)


def test_a_bare_number_is_still_a_house_number_when_the_house_is_asked_for():
    parts = privacy.prepare("1204", privacy.Case("ADDRESS_ISSUE", asked="line1")).address
    assert parts.line1 == "1204" and not parts.bad_pincode


@pytest.mark.parametrize("given, then", [("Flat 9, Rose Road, near park, 80001", "ask_pincode"),
                                         ("Flat 9, Rose Road, 80001", "ask_landmark")])
def test_the_customer_is_told_that_the_pincode_is_not_6_digits(given, then):
    context = patch_address(case(), parse_address(given))
    got = decide(said("fix_address"), context)
    assert names(got) == ["bad_pincode", then]
    assert "6" in replies.render("bad_pincode", "en")


def test_a_good_pincode_is_not_called_wrong():
    context = patch_address(case(), parse_address("Flat 9, Rose Road, near park, 560038"))
    assert "bad_pincode" not in names(decide(said("fix_address"), context))
