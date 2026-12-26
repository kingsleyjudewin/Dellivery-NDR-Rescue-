"""A reply that arrives after the case went to the desk (audit H-3)."""
from app.agent.replies import TEMPLATES
from app.cases import store
from tests.service_world import label
from tests.test_service import run

TO_DESK = TEMPLATES["to_desk"]["en"]
OFFER = "Tuesday 22 December, evening. Is that correct?"


async def handed(w, reason):
    case, _ = await w.start()
    row = await store.newest(w.pool, case)
    assert await store.hand_to_desk(w.pool, row, reason)
    return case


def test_a_late_reply_after_silence_is_answered_by_the_agent(empty_database):
    async def scenario(w):
        case = await handed(w, "no_reply")
        assert await w.say(case, "tomorrow evening") == [OFFER]
        assert await w.stage(case) == ("awaiting_confirmation", "agent", None)
        assert "Booked" in (await w.say(case, "yes"))[0] and w.fake.booked() == 1
        assert ("returned_to_agent",) in await w.rows("SELECT type FROM events")

    run(empty_database, scenario)


def test_waiting_for_another_reason_the_customer_is_told_once(empty_database):
    async def scenario(w):
        case = await handed(w, "write_review")
        assert await w.say(case, "tomorrow evening") == [TO_DESK]
        assert await w.say(case, "hello?") == []
        assert await w.stage(case) == ("awaiting_customer", "human", None) and w.fake.booked() == 0

    run(empty_database, scenario)


def test_a_case_an_operator_holds_stays_silent_even_after_silence(empty_database):
    async def scenario(w):
        case = await handed(w, "no_reply")
        assert await store.take_over(w.pool, case, "Asha")
        assert await w.say(case, "tomorrow evening") == []
        assert await w.stage(case) == ("awaiting_customer", "human", None)

    run(empty_database, scenario)


def test_after_stop_a_late_reply_gets_nothing(empty_database):
    async def scenario(w):
        case = await handed(w, "no_reply")
        await w.say(case, "STOP")
        assert await w.say(case, "tomorrow evening") == []

    run(empty_database, scenario)
