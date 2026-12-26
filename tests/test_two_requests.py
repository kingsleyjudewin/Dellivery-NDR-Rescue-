"""One message asking for two things: remember both, confirm one at a time (audit H-4)."""
from app.agent.replies import TEMPLATES
from tests.service_world import label
from tests.test_service import run

ADDRESS = "Flat 4B, MG Road, near Metro Station, 560038"
BOTH = "New address is Flat 4B, MG Road, near Metro Station, 560038, come tomorrow evening"
UPDATED = TEMPLATES["done_address"]["en"]
SLOT = "Tuesday 22 December, evening. Is that correct?"
BOOKED = "Booked. We will attempt delivery on Tuesday 22 December, evening."


async def rows(w):
    return [a for (a,) in await w.rows("SELECT action FROM tms_writes ORDER BY created_at")]


async def both_in_turn(w, case):
    assert await w.say(case, "yes") == [UPDATED, SLOT]
    assert await rows(w) == ["address"] and w.fake.booked() == 0  # one yes, one change
    assert await w.say(case, "yes") == [BOOKED]
    assert await rows(w) == ["address", "reattempt"] and w.fake.booked() == 1
    assert w.fake.shipments["AWB1"]["address"]["pincode"] == "560038"


def test_an_address_and_a_time_are_both_kept(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        asked = await w.say(case, BOTH)
        assert asked[0].startswith("New address: ") and "tomorrow" not in asked[0].lower()
        await both_in_turn(w, case)

    run(empty_database, scenario)


def test_the_time_survives_the_questions_about_the_address(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "New address is Flat 4B, MG Road, 560038, come tomorrow evening")  # no landmark
        await w.say(case, "near Metro Station")
        await both_in_turn(w, case)

    run(empty_database, scenario)


def test_a_time_given_instead_of_yes_is_kept_and_the_address_asked_again(empty_database):
    async def scenario(w):
        w.script.answers["yes but tomorrow evening"] = label("reschedule", "tomorrow", "evening")
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        await w.say(case, ADDRESS)
        again = await w.say(case, "yes but tomorrow evening")
        assert again[0].startswith("New address: ") and await rows(w) == []
        await both_in_turn(w, case)

    run(empty_database, scenario)


def test_paying_online_and_a_time_are_both_kept(empty_database):
    async def scenario(w):
        w.script.answers["I will pay online, come tomorrow evening"] = label("pay_online", "tomorrow", "evening")
        case, _ = await w.start(reason="COD_NOT_READY")
        await w.say(case, "I will pay online, come tomorrow evening")
        assert await w.say(case, "yes") == [TEMPLATES["done_prepaid"]["en"], SLOT]
        assert await rows(w) == ["prepaid"]
        assert await w.say(case, "yes") == [BOOKED]

    run(empty_database, scenario)


def test_a_slot_word_in_an_address_is_not_a_request(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        await w.say(case, "Flat 4B, MG Road, near Morning Star School, 560038")
        assert await w.say(case, "yes") == [UPDATED, TEMPLATES["ask_day_slot"]["en"]]

    run(empty_database, scenario)
