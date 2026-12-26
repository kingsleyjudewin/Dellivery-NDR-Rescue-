"""A write stuck for a person: check it, and release it only when the TMS does not have it (audit H-7)."""
from datetime import timedelta

from app.cases.desk import Desk
from tests.desk_world import desk_world
from tests.service_world import query
from tests.test_service import run
from tests.test_worker import worker_for


def stuck(world, present: bool):
    """A booking now waiting for a person. present: whether the TMS in fact has it."""
    case = world.start()
    world.say(case, "tomorrow evening")
    world.say(case, "yes")
    write = str(world.rows("SELECT id FROM tms_writes")[0][0])
    world.rows("UPDATE tms_writes SET status='manual_review' RETURNING 1")
    if not present:
        world.fake.shipments["AWB001"].update(status="NDR", next_attempt=None)
    world.login("Asha")
    return case, write


def status(world):
    return world.rows("SELECT status FROM tms_writes ORDER BY created_at")


def release(world, case, write, reason="Courier confirmed nothing was booked"):
    return world.desk(case, f"writes/{write}/release", {"reason": reason})


def test_check_again_marks_it_verified_when_the_tms_has_it(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case, write = stuck(world, present=True)
        answer = world.desk(case, f"writes/{write}/check")
        assert answer.status_code == 200 and answer.json()["status"] == "verified"


def test_it_is_released_only_when_a_fresh_read_shows_it_is_absent(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case, write = stuck(world, present=True)
        refused = release(world, case, write)
        assert refused.status_code == 409 and status(world) == [("verified",)]


def test_an_unreadable_shipment_releases_nothing(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case, write = stuck(world, present=False)
        del world.fake.shipments["AWB001"]
        assert release(world, case, write).status_code == 409 and status(world) == [("manual_review",)]


def test_releasing_records_who_and_why_and_allows_a_new_booking(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case, write = stuck(world, present=False)
        assert world.desk(case, f"writes/{write}/check").json()["status"] == "manual_review"
        assert release(world, case, write, reason="").status_code == 422
        answer = release(world, case, write)
        assert answer.status_code == 200 and answer.json()["status"] == "rejected"
        assert "released" in answer.json()["summary"]
        assert world.rows("SELECT actor, detail->>'reason' FROM events WHERE type='write_released'") == \
            [("operator:Asha", "Courier confirmed nothing was booked")]
        world.say(case, "tomorrow morning")
        world.say(case, "yes")
        assert status(world) == [("rejected",), ("acknowledged",)] or status(world) == [("rejected",), ("verified",)]
        assert world.fake.shipments["AWB001"]["next_attempt"]["slot"] == "morning"


def test_stop_messages_cannot_be_released(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case = world.start()
        world.say(case, "STOP")
        write = str(world.rows("SELECT id FROM tms_writes")[0][0])
        world.rows("UPDATE tms_writes SET status='manual_review' RETURNING 1")
        world.fake.shipments["AWB001"]["opted_out"] = False
        world.login("Asha")
        assert release(world, case, write).status_code == 409 and status(world) == [("manual_review",)]


def test_a_released_write_is_never_sent_even_after_a_restart(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        w.fake.read_faults.extend(["500"] * 3)

        async def unreadable(*_args):
            return None

        real, w.service.writer._returned = w.service.writer._returned, unreadable
        await w.say(case, "yes")  # saved, never sent
        w.service.writer._returned = real
        w.fake.read_faults.clear()
        await query(w.pool, "UPDATE tms_writes SET status='manual_review' RETURNING 1")
        write = (await w.rows("SELECT id FROM tms_writes"))[0][0]
        desk = Desk(w.service, "t")
        row = await desk.row(case)
        await desk.release(row, "Asha", write, "never sent")
        await query(w.pool, "UPDATE tms_writes SET next_try_at=now() - interval '1 hour' RETURNING 1")
        worker, clock = worker_for(w)  # a fresh worker, as after a restart
        clock.forward(minutes=10)
        await worker.retry_writes()
        await w.service.writer.run(await w.service.tms_for("t"), write, 10**12)
        assert not [c for c in w.fake.calls if c[0] == "POST"] and w.fake.booked() == 0
        assert await w.rows("SELECT status, last_error FROM tms_writes") == [("rejected", "RELEASED")]

    run(empty_database, scenario)


def test_nothing_is_released_by_itself(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        await w.say(case, "yes")
        await query(w.pool, "UPDATE tms_writes SET status='manual_review' RETURNING 1")
        worker, clock = worker_for(w)
        for _ in range(3):
            clock.forward(hours=2)
            await worker.tick()
        assert await w.rows("SELECT status FROM tms_writes") == [("manual_review",)]

    run(empty_database, scenario)


def test_the_desk_is_told_to_review_not_to_wait(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        case, _write = stuck(world, present=False)
        world.say(case, "tomorrow morning")
        world.say(case, "yes")
        newest = str(world.rows("SELECT id FROM cases ORDER BY created_at DESC LIMIT 1")[0][0])
        world.desk(newest, "takeover")
        from datetime import datetime, timedelta
        from app.agent.dates import IST, fit_date
        now = datetime.now(IST)
        day = fit_date(now.date() + timedelta(days=1), "morning", now).date
        answer = world.desk(newest, "actions", {"action": "reattempt", "date": day.isoformat(), "slot": "morning"})
        assert answer.status_code == 409 and "Check TMS again" in answer.json()["error"]["message"]
