"""A returned shipment takes no booking, address or payment change (audit C-1)."""
import asyncio
import time

import pytest

from app.agent.replies import TEMPLATES
from app.tms.writer import create
from tests.desk_world import desk_world
from tests.service_world import label
from tests.test_service import run
from tests.test_worker import worker_for

ADDRESS = "Flat 4B, MG Road, near Metro Station, 560038"


def said(name):
    return TEMPLATES[name]["en"]


async def book(w, case):
    await w.say(case, "tomorrow evening")
    return await w.say(case, "yes")


def test_a_new_conversation_after_a_return_books_nothing(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="CUSTOMER_REFUSED")
        await w.say(case, "send it back")
        await w.say(case, "yes")
        again, opening = await w.start("AWB1")
        assert opening == [said("being_returned")]
        await book(w, again)
        assert w.fake.booked() == 0 and w.fake.shipments["AWB1"]["status"] == "RTO_CONFIRMED"
        assert ("human", "returned") in await w.rows("SELECT owner, handoff_reason FROM cases WHERE stage <> 'closed'")

    run(empty_database, scenario)


def test_a_return_the_tms_reports_stops_a_new_conversation(empty_database):
    async def scenario(w):
        w.fake.add("AWB1")
        w.fake.shipments["AWB1"]["status"] = "RTO_CONFIRMED"
        case, opening = await w.start("AWB1")
        assert opening == [said("being_returned")]
        assert (await w.start("AWB1")) == (case, opening)  # asking twice changes nothing

    run(empty_database, scenario)


@pytest.mark.parametrize("reason, first", [("CUSTOMER_NOT_REACHABLE", "tomorrow evening"),
                                           ("ADDRESS_ISSUE", ADDRESS), ("COD_NOT_READY", "pay online")])
def test_a_return_seen_at_the_yes_stops_the_write(empty_database, reason, first):
    async def scenario(w):
        w.script.answers["pay online"] = label("pay_online")
        case, _ = await w.start(reason=reason)
        await w.say(case, first)
        w.fake.shipments["AWB1"]["status"] = "RTO_CONFIRMED"
        assert await w.say(case, "yes") == [said("being_returned")]
        assert not [c for c in w.fake.calls if c[0] == "POST"]
        assert (await w.stage(case))[1] == "human"

    run(empty_database, scenario)


def test_a_return_we_hold_stops_the_write_even_if_the_tms_does_not_show_it(empty_database):
    async def scenario(w):
        case, _ = await w.start(reason="CUSTOMER_REFUSED")
        await w.say(case, "send it back")
        await w.say(case, "yes")
        w.fake.shipments["AWB1"]["status"] = "NDR"  # the TMS is behind
        again, opening = await w.start("AWB1")
        assert opening == [said("being_returned")]

    run(empty_database, scenario)


def test_a_return_and_a_booking_at_the_same_moment_save_only_one(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        ndr = w.fake.ndrs["AWB1"]["ndr_id"]

        async def save(action, body, number):
            async with w.pool.connection() as conn, conn.transaction():
                await create(conn, tenant_id="t", case_id=case, ndr_id=ndr, awb="AWB1", action=action, body=body,
                             decision_no=number)

        for turn in range(10):
            await asyncio.gather(save("rto", {"reason": "customer request"}, turn * 2),
                                 save("reattempt", {"date": "2026-12-22", "slot": "evening"}, turn * 2 + 1),
                                 return_exceptions=True)
            assert await w.rows("SELECT count(*) FROM tms_writes") == [(1,)]
            await w.rows("DELETE FROM tms_writes RETURNING 1")

    run(empty_database, scenario)


def test_the_desk_cannot_change_a_returned_shipment(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case = world.start()
        world.login("Asha")
        world.desk(case, "takeover")
        world.fake.shipments["AWB001"]["status"] = "RTO_CONFIRMED"
        from datetime import date, datetime, timedelta
        from app.agent.dates import IST, fit_date
        now = datetime.now(IST)
        day = fit_date(now.date() + timedelta(days=1), "evening", now).date
        answer = world.desk(case, "actions", {"action": "reattempt", "date": day.isoformat(), "slot": "evening"})
        assert answer.status_code == 409 and "returned" in answer.json()["error"]["message"]
        assert not [c for c in world.fake.calls if c[0] == "POST"]


def test_one_shipment_the_tms_cannot_show_does_not_stop_the_others_being_contacted(empty_database):
    async def scenario(w):
        worker, _clock = worker_for(w, max_open_cases=50)
        w.fake.add("AWB1", attempt_no=2)  # first in the queue
        w.fake.add("AWB2")
        answer = w.fake._apply
        w.fake._apply = lambda method, path, *rest: (
            (400, {"error": {"code": "BAD_REQUEST", "message": "unreadable"}}) if path == ["shipments", "AWB1"]
            else answer(method, path, *rest))
        await worker.sweep()
        await worker.contact()
        assert await w.rows("SELECT awb FROM cases") == [("AWB2",)]

    run(empty_database, scenario)


def test_an_awb_the_tms_does_not_know_is_not_called_a_return(empty_database):
    async def scenario(w):
        w.fake.add("AWB1")
        del w.fake.shipments["AWB1"]
        _case, opening = await w.start("AWB1")
        assert said("being_returned") not in opening and len(opening) == 2

    run(empty_database, scenario)
