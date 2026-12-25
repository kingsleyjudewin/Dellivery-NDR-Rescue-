import json
import re
from pathlib import Path

import pytest

from app.agent.address import parse_address
from app.agent.privacy import Case, mask, prepare
from tests.gold import gold_rows
from tests.test_address import MESSY

FIXTURES = Path(__file__).parent / "data/fixtures/privacy_cases.jsonl"
CASES = [json.loads(line) for line in FIXTURES.read_text().splitlines()]
NOT_REACHABLE = Case("CUSTOMER_NOT_REACHABLE")


def leaks(masked: str) -> list[str]:
    """Phone numbers in any spacing, and pincodes."""
    return re.findall(r"\d(?:[\s\-.()]*\d){6,}|\d{6}", masked)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_fixture(case):
    got = prepare(case["text"], Case(case["reason_code"], pending=case["pending"], asked=case["asked"]))
    assert ("llm" if got.masked is not None else "local") == case["route"]
    assert (got.understanding.intent if got.understanding else None) == case["intent"]
    for secret in case["must_not_leak"]:
        assert secret not in (got.masked or "")
    assert not leaks(got.masked or "")


def test_stop_is_a_local_opt_out():
    for text in ("STOP", "stop", " Stop. "):
        assert prepare(text, NOT_REACHABLE).understanding.intent == "opt_out"


def test_stop_wasting_my_time_is_not_an_opt_out():
    for case in (NOT_REACHABLE, Case("ADDRESS_ISSUE")):
        got = prepare("stop wasting my time", case)
        assert got.understanding is None and got.masked == "stop wasting my time"


def test_no_address_written_for_this_project_reaches_the_llm():
    for text, line1, _landmark, pincode in MESSY.values():
        if line1 or pincode:
            for case in (NOT_REACHABLE, Case("ADDRESS_ISSUE")):
                assert prepare(text, case).masked is None, text


def test_gold_messages_that_are_not_addresses_still_reach_the_llm():
    """The stricter rules must not push ordinary requests into the local path."""
    kept = []
    for row in gold_rows():
        if row["gold"]["action"] in ("address_update", "opt_out", "no_reply"):
            continue
        got = prepare(row["customer_turns"][0], Case(row["reason_code"]))
        if got.masked is None:
            kept.append((row["conversation_id"], row["customer_turns"][0]))
    assert not kept, kept


def test_stored_name_and_address_are_hidden():
    case = Case("CUSTOMER_NOT_REACHABLE", customer_name="Asha Testperson", line1="Imaginary Villa")
    got = mask("this is asha, Asha Testperson, of Imaginary Villa. mail a@b.co", case)
    assert got == "this is [hidden], [hidden], of [hidden]. mail [email]"


def test_gold_messages_leak_nothing():
    sent = 0
    for row in gold_rows():
        case = Case(row["reason_code"])
        for text in row["customer_turns"]:
            masked = prepare(text, case).masked
            if masked is None:
                continue
            sent += 1
            assert not leaks(masked), row["conversation_id"]
            assert row["gold"].get("line1", "no address") not in masked, row["conversation_id"]
    assert sent > 100  # the test would prove nothing if every message stayed local


@pytest.mark.parametrize("text, language", [
    ("My house is Flat 9, Hill Road, 400021", "en"), ("Ghar Flat 9, Hill Road ke paas hai, 400021", "hinglish"),
    ("Flat 9, Hill Road, 400021", "unknown"), ("yes", "unknown"), ("STOP", "unknown"),
    ("veedu 9, Hill Road, 600020", "ta"), ("मकान 9, गांधी नगर, 110016", "hi"),
])
def test_the_language_of_a_locally_handled_message(text, language):
    case = Case("ADDRESS_ISSUE", pending="address" if text == "yes" else None)
    assert prepare(text, case).understanding.language == language


def test_an_ordinary_sentence_with_a_comma_is_read_by_the_model():
    plain = Case("CUSTOMER_NOT_REACHABLE")
    for sentence in ("That works for us, go ahead with it", "ok, leave it with the guard downstairs"):
        assert prepare(sentence, plain).masked == sentence
    for fragments in ("Alpha Meadows, Beta Fields", "yes, Alpha Meadows, Beta Fields, Gamma Hill"):
        assert prepare(fragments, plain).masked is None


def test_several_yes_phrases_together_are_a_yes_only_when_confirming():
    confirming = Case("CUSTOMER_NOT_REACHABLE", pending="slot")
    assert prepare("yes ok", confirming).understanding.intent == "yes"
    assert prepare("yes ok but friday", confirming).understanding is None
    assert prepare("yes ok", Case("CUSTOMER_NOT_REACHABLE")).understanding is None


def test_the_pincode_label_does_not_stay_in_the_house_line():
    parts = parse_address("House 7 Alpha Road, Beta temple ke paas 560038 pin code hai")
    assert parts.line1 == "House 7 Alpha Road" and parts.pincode == "560038"

