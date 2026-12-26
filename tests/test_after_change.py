"""After an address or payment change, ask for a day; book only after a second yes (audit H-1)."""
import pytest

from app.agent.replies import TEMPLATES
from tests.service_world import label
from tests.test_service import run
from tests.test_worker import worker_for

ADDRESS = "Flat 4B, MG Road, near Metro Station, 560038"
ASK_DAY = TEMPLATES["ask_day_slot"]["en"]
UPDATED = TEMPLATES["done_address"]["en"]


async def changed(w, reason="ADDRESS_ISSUE", first=ADDRESS):
    w.script.answers |= {"pay online": label("pay_online"), "evening": label("reschedule", slot="evening")}
    case, _ = await w.start(reason=reason)
    await w.say(case, first)
    return case, await w.say(case, "yes")


@pytest.mark.parametrize("reason, first, done", [("ADDRESS_ISSUE", ADDRESS, "done_address"),
                                                 ("COD_NOT_READY", "pay online", "done_prepaid")])
def test_the_change_is_saved_on_the_first_yes_and_a_day_is_asked(empty_database, reason, first, done):
    async def scenario(w):
        case, answer = await changed(w, reason, first)
        assert answer == [TEMPLATES[done]["en"], ASK_DAY]
        assert await w.rows("SELECT count(*) FROM tms_writes") == [(1,)] and w.fake.booked() == 0
        offer = await w.say(case, "tomorrow evening")
        assert offer == ["Tuesday 22 December, evening. Is that correct?"] and w.fake.booked() == 0
        assert "Booked" in (await w.say(case, "yes"))[0] and w.fake.booked() == 1

    run(empty_database, scenario)


def test_silence_after_the_question_sends_no_reminder_and_makes_no_desk_case(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        await changed(w)
        for _ in range(3):
            clock.forward(hours=2)
            await worker.timers()
        assert await w.rows("SELECT stage, owner, outcome FROM cases") == [("closed", "agent", "address")]
        assert await w.rows("SELECT count(*) FROM messages WHERE template='reminder'") == [(0,)]

    run(empty_database, scenario)


@pytest.mark.parametrize("answer", ["no", "ok", "thanks"])
def test_declining_the_question_stays_quiet_at_the_desk(empty_database, answer):
    async def scenario(w):
        case, _ = await changed(w)
        assert await w.say(case, answer) == [UPDATED]
        assert await w.rows("SELECT count(*), bool_or(owner='human') FROM cases") == [(1, False)]
        assert w.fake.booked() == 0

    run(empty_database, scenario)


def test_no_day_is_asked_when_a_delivery_is_already_booked(empty_database):
    async def scenario(w):
        w.script.answers["new address"] = label("fix_address")
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        await w.say(case, "yes")
        await w.say(case, "new address: " + ADDRESS)
        assert await w.say(case, "yes") == [UPDATED]

    run(empty_database, scenario)


def test_no_day_is_asked_once_the_shipment_is_being_returned(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        await w.say(case, ADDRESS)
        real = w.fake._write

        def write_then_return(shipment, action, body):
            answer = real(shipment, action, body)
            shipment["status"] = "RTO_CONFIRMED"
            return answer

        w.fake._write = write_then_return
        assert await w.say(case, "yes") == [UPDATED]

    run(empty_database, scenario)
