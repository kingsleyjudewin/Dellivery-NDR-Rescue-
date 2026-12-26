import asyncio

import pytest

from app.agent.replies import TEMPLATES
from app.agent.understand import UNCLEAR
from app.cases import store
from app.cases.service import NotFound
from tests.service_world import label, world

BOOKED = "Booked. We will attempt delivery on Tuesday 22 December, evening."
STOPPED = TEMPLATES["done_opt_out"]["en"]
WAIT = TEMPLATES["write_unknown"]["en"]
ADDRESS = "Flat 4B, Rose Apartments, near City Park, 560038"


def run(url, scenario, **options):
    async def go():
        async with world(url, **options) as w:
            await scenario(w)

    asyncio.run(go())


def test_a_day_is_confirmed_then_booked_once(empty_database):
    async def scenario(w):
        case, opening = await w.start()
        assert len(opening) == 2 and "Plum" in opening[0]
        assert await w.say(case, "tomorrow evening") == ["Tuesday 22 December, evening. Is that correct?"]
        assert w.fake.booked() == 0
        assert await w.say(case, "yes") == [BOOKED]
        assert w.fake.booked() == 1
        assert await w.stage(case) == ("closed", "agent", "reattempt")
        assert await w.rows("SELECT status FROM tms_writes") == [("verified",)]

    run(empty_database, scenario)


def test_an_address_is_parsed_locally_checked_and_written(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        asked = await w.say(case, ADDRESS)
        assert "Flat 4B" in asked[0] and "560038" in asked[0] and w.script.seen == []
        assert await w.say(case, "yes") == [TEMPLATES["done_address"]["en"], TEMPLATES["ask_day_slot"]["en"]]
        assert w.fake.shipments["AWB1"]["address"]["line1"] == "Flat 4B, Rose Apartments"
        draft = (await w.rows("SELECT draft FROM cases"))[0][0]
        assert not {"line1", "landmark", "pincode"} & set(draft)  # removed when the case closed

    run(empty_database, scenario)


def test_an_unserved_pincode_is_asked_again_then_goes_to_the_desk(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        assert "560001" in (await w.say(case, ADDRESS.replace("560038", "560001")))[0]
        await w.say(case, "560001")
        assert await w.stage(case) == ("awaiting_customer", "human", None)
        assert await w.say(case, "hello?") == [] and w.fake.booked(event="ADDRESS_UPDATED") == 0

    run(empty_database, scenario)


def test_a_5_digit_pincode_is_asked_for_again(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        assert await w.say(case, ADDRESS.replace("560038", "56003")) == [TEMPLATES["bad_pincode"]["en"],
                                                                       TEMPLATES["ask_pincode"]["en"]]
        assert "560038" in (await w.say(case, "560038"))[0]

    run(empty_database, scenario)


def test_two_messages_at_once_are_handled_one_after_the_other(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        first, second = await asyncio.gather(w.say(case, "tomorrow evening"), w.say(case, "tomorrow morning"))
        assert first and second and w.script.most_at_once == 1

    run(empty_database, scenario)


def test_two_yes_at_once_book_once(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        answers = await asyncio.gather(w.say(case, "yes"), w.say(case, "yes"))
        assert w.fake.booked() == 1 and [BOOKED] in answers

    run(empty_database, scenario)


@pytest.mark.parametrize("together", [False, True], ids=["one after the other", "at the same time"])
def test_the_same_client_id_is_processed_once(empty_database, together):
    async def scenario(w):
        case, _ = await w.start()
        calls = [w.say(case, "tomorrow evening", "m-1") for _ in range(2)]
        answers = await asyncio.gather(*calls) if together else [await call for call in calls]
        assert answers[0] == answers[1] and len(answers[0]) == 1
        assert len(w.script.seen) == 1
        assert await w.rows("SELECT count(*) FROM messages WHERE sender='customer'") == [(1,)]

    run(empty_database, scenario)


def test_takeover_while_the_reply_is_being_prepared_drops_it(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        w.script.hold = asyncio.Event()
        reply = asyncio.create_task(w.say(case, "tomorrow evening"))
        await w.script.started.wait()
        assert await store.take_over(w.pool, case, "asha")
        w.script.hold.set()
        assert await reply == []
        assert await w.rows("SELECT count(*) FROM messages WHERE reply_to IS NOT NULL") == [(0,)]
        assert (await w.stage(case))[1] == "human"

    run(empty_database, scenario)


def test_takeover_after_the_reply_keeps_it_and_silences_the_agent(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        assert await w.say(case, "tomorrow evening")
        assert await store.take_over(w.pool, case, "asha")
        assert await w.say(case, "yes") == [] and w.fake.booked() == 0
        assert not await store.take_over(w.pool, case, "ravi")  # one owner
        assert await store.hand_back(w.pool, case, "asha")
        assert await w.say(case, "tomorrow evening")

    run(empty_database, scenario)


@pytest.mark.parametrize("after_apply, booking", [(True, "verified"), (False, "rejected")],
                         ids=["booking already made", "booking arrives after the opt-out"])
def test_stop_while_a_write_is_in_progress(empty_database, after_apply, booking):
    async def scenario(w):
        w.gate.after_apply = after_apply
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        w.gate.closed = asyncio.Event()
        yes = asyncio.create_task(w.say(case, "yes"))
        await w.gate.arrived.wait()
        assert await w.say(case, "STOP", budget=5) == [STOPPED]  # does not wait for the lease
        w.gate.closed.set()
        assert await yes == []  # nothing is said after the opt-out confirmation
        assert await w.stage(case) == ("closed", "agent", "opted_out")
        assert await w.rows("SELECT action, status FROM tms_writes ORDER BY action") == \
            [("opt_out", "verified"), ("reattempt", booking)]
        assert w.fake.booked() == (booking == "verified")
        assert await w.say(case, "STOP") == [] and await w.say(case, "tomorrow evening") == []

    run(empty_database, scenario)


def test_stop_while_the_tms_is_failing(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        w.fake.write_faults.extend(["500"] * 10_000)
        assert await w.say(case, "stop", budget=0.3) == [STOPPED]
        assert await w.rows("SELECT count(*) FROM opt_outs") == [(1,)]
        assert await w.stage(case) == ("closed", "agent", "opted_out")
        assert await w.rows("SELECT action, status FROM tms_writes") == [("opt_out", "unknown")]
        again, messages = await w.start()
        assert messages == []

    run(empty_database, scenario)


def test_in_an_eval_tenant_stop_silences_one_awb_only(empty_database):
    async def scenario(w):
        first, _ = await w.start("AWB1")
        second, _ = await w.start("AWB2")  # the same phone, as with every sandbox NDR
        assert await w.say(first, "STOP") == [STOPPED]
        assert await w.say(first, "tomorrow evening") == [] and (await w.start("AWB1"))[1] == []
        assert (await w.stage(second))[0] == "awaiting_customer"
        assert await w.say(second, "tomorrow evening")
        assert await w.say(second, "yes") == [BOOKED] and w.fake.booked("AWB2") == 1
        third, opening = await w.start("AWB3")
        assert len(opening) == 2

    run(empty_database, scenario)


def test_a_desk_tenant_still_blocks_by_phone(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        first, _ = await w.start("AWB1")
        second, _ = await w.start("AWB2")
        assert await w.say(first, "STOP") == [STOPPED]
        assert await w.stage(second) == ("closed", "agent", "opted_out")
        assert await w.say(second, "tomorrow evening") == []
        assert (await w.start("AWB3"))[1] == []

    run(empty_database, scenario)


def test_the_backup_is_used_only_when_the_model_fails_and_still_confirms(empty_database):
    async def scenario(w):
        w.script.answers["come tomorrow morning"] = UNCLEAR  # both tries failed
        case, _ = await w.start()
        assert "morning" in (await w.say(case, "come tomorrow morning"))[0] and w.fake.booked() == 0
        await w.say(case, "tomorrow evening")
        paths = await w.rows("SELECT understanding->>'path' FROM messages WHERE sender='customer' ORDER BY id")
        assert paths == [("backup",), ("llm",)]
        assert await w.say(case, "yes") == [BOOKED]

    run(empty_database, scenario)


def test_an_unconfirmed_write_says_so_and_stays_executing(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        w.fake.write_faults.extend(["timeout"] * 10_000)
        assert await w.say(case, "yes", budget=0.3) == [WAIT]
        assert (await w.stage(case))[0] == "executing"
        assert await w.say(case, "ok") == [WAIT]

    run(empty_database, scenario)


def test_ok_after_closing_repeats_the_outcome_once(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        await w.say(case, "yes")
        assert await w.say(case, "ok") == [BOOKED]
        assert await w.say(case, "thanks") == []
        assert await w.rows("SELECT count(*) FROM cases") == [(1,)]

    run(empty_database, scenario)


def test_a_change_after_booking_uses_a_linked_case_and_the_same_id(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        await w.say(case, "yes")
        assert "morning" in (await w.say(case, "tomorrow morning"))[0]
        assert "morning" in (await w.say(case, "yes"))[0]
        assert w.fake.shipments["AWB1"]["next_attempt"]["slot"] == "morning"
        assert await w.rows("SELECT count(*) FROM cases") == [(2,)]
        assert await w.rows("SELECT count(*) FROM tms_writes WHERE replaced_at IS NULL") == [(1,)]

    run(empty_database, scenario)


def test_a_change_after_a_return_goes_to_the_desk_once(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="CUSTOMER_REFUSED")
        await w.say(case, "send it back")
        await w.say(case, "yes")
        assert await w.say(case, "tomorrow evening") == [TEMPLATES["to_desk"]["en"]]
        assert await w.say(case, "tomorrow evening") == []
        assert await w.rows("SELECT owner, handoff_reason FROM cases WHERE stage <> 'closed'") == [("human", "after_close")]

    run(empty_database, scenario)


def test_starting_again(empty_database):
    async def scenario(w):
        case, opening = await w.start()
        assert await w.start() == (case, opening)  # a retried request
        await w.say(case, "tomorrow evening")
        second, _ = await w.start()
        assert second != case
        assert await w.stage(case) == ("closed", "agent", "superseded")
        assert await w.say(case, "tomorrow evening")  # the old id still works

    run(empty_database, scenario)


def test_an_unknown_reason_goes_to_the_desk_and_unknown_ids_are_refused(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="SOMETHING_NEW")
        assert (await w.stage(case))[1] == "human"
        for missing in ("nope", "00000000-0000-0000-0000-000000000000"):
            with pytest.raises(NotFound):
                await w.say(missing, "hi")
        with pytest.raises(NotFound):
            await w.service.start_case("t", "NO-SUCH", 10**12)

    run(empty_database, scenario)


def test_nothing_private_is_in_events_or_sent_to_the_llm(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "I am Test Customer, call 9000000001 tomorrow evening please")
        await w.say(case, ADDRESS)
        events = str(await w.rows("SELECT detail FROM events"))
        assert not any(secret in events for secret in ("9000000001", "Rose", "560038", "Test"))
        assert not any(secret in str(w.script.seen) for secret in ("9000000001", "Rose", "560038", "Test"))
        assert await w.rows("SELECT count(*) FROM ndrs WHERE pii_enc IS NOT NULL AND phone_hash NOT LIKE '%%9000000001%%'") == [(1,)]

    run(empty_database, scenario)


def test_a_question_is_answered_from_the_tms_facts(empty_database):
    async def scenario(w):
        w.script.answers["how much?"] = label("question", question="amount", language="en")
        case, _ = await w.start()
        assert (await w.say(case, "how much?"))[0] == "It is your Plum order: Kurta. Amount due: ₹499."

    run(empty_database, scenario)
