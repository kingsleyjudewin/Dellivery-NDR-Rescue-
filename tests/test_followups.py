"""Questions, thanks and changes after a booking are answered from what was confirmed (audit H-2)."""
import pytest

from app.agent.replies import TEMPLATES
from tests.service_world import label
from tests.test_service import run

ADDRESS = "Flat 4B, MG Road, near Metro Station, 560038"
BOOKED = "Booked. We will attempt delivery on Tuesday 22 December, evening."


async def booked(w, **start):
    w.script.answers |= {"evening please": label("reschedule", slot="evening"),
                         "make it morning": label("reschedule", slot="morning")}
    case, _ = await w.start(**start)
    await w.say(case, "tomorrow evening")
    assert await w.say(case, "yes") == [BOOKED]
    return case


@pytest.mark.parametrize("question", ["when will it come?", "what time?", "kab aayega?", "எப்போது வரும்?"])
def test_when_is_answered_from_the_booking(empty_database, question):
    async def scenario(w):
        case = await booked(w)
        answer = await w.say(case, question)
        assert len(answer) == 1 and "22" in answer[0] and "?" not in answer[0]
        assert await w.rows("SELECT count(*), bool_or(owner='human') FROM cases") == [(1, False)]

    run(empty_database, scenario)


def test_which_address_is_answered_from_what_was_confirmed(empty_database):
    async def scenario(w):
        case = await booked(w)
        assert await w.say(case, "which address?") == [TEMPLATES["address_unchanged"]["en"]]
        other, _ = await w.start("AWB2", reason="ADDRESS_ISSUE")
        await w.say(other, ADDRESS)
        await w.say(other, "yes")
        answer = await w.say(other, "which address?")
        assert "Flat 4B" in answer[0] and "560038" in answer[0]
        assert await w.say(other, "when will it come?") == [TEMPLATES["no_booking"]["en"]]
        assert await w.rows("SELECT count(*), bool_or(owner='human') FROM cases") == [(2, False)]

    run(empty_database, scenario)


def test_thanks_gets_one_short_reply_and_no_question(empty_database):
    async def scenario(w):
        case = await booked(w)
        assert await w.say(case, "thanks") == [BOOKED]
        assert await w.say(case, "ok") == []

    run(empty_database, scenario)


def test_the_same_slot_again_repeats_the_booking(empty_database):
    async def scenario(w):
        case = await booked(w)
        assert await w.say(case, "evening please") == [BOOKED]
        assert await w.rows("SELECT count(*) FROM cases") == [(1,)] and w.fake.booked() == 1

    run(empty_database, scenario)


def test_a_new_slot_is_repeated_then_replaces_the_booking(empty_database):
    async def scenario(w):
        case = await booked(w)
        asked = await w.say(case, "make it morning")
        assert asked == ["Tuesday 22 December, morning. Is that correct?"]
        assert w.fake.booked() == 1  # nothing changes before the yes
        assert "morning" in (await w.say(case, "yes"))[0]
        assert w.fake.shipments["AWB1"]["next_attempt"] == {"date": "2026-12-22", "slot": "morning"}
        assert await w.rows("SELECT count(*) FROM tms_writes WHERE replaced_at IS NULL AND status <> 'rejected'") == [(1,)]

    run(empty_database, scenario)


def test_thanks_after_a_question_still_gets_its_one_reply(empty_database):
    async def scenario(w):
        case = await booked(w)
        assert await w.say(case, "what time will it come?") == [BOOKED]
        assert await w.say(case, "thanks") == [BOOKED]
        assert await w.say(case, "ok") == []

    run(empty_database, scenario)
