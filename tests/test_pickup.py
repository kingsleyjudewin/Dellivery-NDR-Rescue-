"""New failures are read and contacted with nobody using the app."""
from dataclasses import replace
from datetime import timedelta

from tests.test_worker import run, worker_for


def person(n):
    return {"name": "Test", "phone": f"90000001{n:02d}", "preferred_language": None}


async def unused(w, worker, clock, minutes):
    """Nobody touches the app: the clock moves by exactly what the worker asks to sleep."""
    end = clock() + timedelta(minutes=minutes)
    while True:
        pause = await worker.unattended()
        if clock() + pause > end:
            return
        clock.forward(seconds=pause.total_seconds())


async def cases(w):
    return [a for (a,) in await w.rows("SELECT awb FROM cases ORDER BY created_at, awb")]


def test_a_new_failure_is_contacted_within_30_minutes_with_nobody_there(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        worker, clock = worker_for(w)
        w.service.now = clock  # one clock for the app and the worker
        clock.forward(minutes=11)  # idle
        await unused(w, worker, clock, 1)  # one scan has just finished
        w.fake.add("NEW1", customer=person(1))
        added = clock()
        while not await cases(w):
            assert clock() - added <= timedelta(minutes=30)
            pause = await worker.unattended()
            if not await cases(w):
                clock.forward(seconds=pause.total_seconds())
        assert clock() - added <= timedelta(minutes=30)
        assert await cases(w) == ["NEW1"]

    run(empty_database, scenario)


def test_an_idle_hour_reads_the_tms_and_not_the_database(empty_database, monkeypatch):
    async def scenario(w):
        w.fake.add("OLD1", customer=person(1))
        worker, clock = worker_for(w, max_open_cases=0)
        clock.forward(minutes=11)
        await unused(w, worker, clock, 1)
        used, real = [], w.pool.connection
        monkeypatch.setattr(w.pool, "connection", lambda *a, **k: used.append(1) or real(*a, **k))
        before = len(w.fake.calls)
        await unused(w, worker, clock, 65)
        assert len(used) == 0
        assert len([c for c in w.fake.calls[before:] if c[1] == "/v1/ndr"]) == 3  # every 20 minutes

    run(empty_database, scenario)


def test_the_last_24_hours_go_first_with_brands_and_second_attempts_inside_each(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        worker, clock = worker_for(w, max_open_cases=4)
        old = (clock() - timedelta(days=3)).isoformat()
        new = (clock() - timedelta(hours=2)).isoformat()
        for n, (awb, brand, attempt, at) in enumerate([
                ("OLD-A", "Plum", 2, old), ("OLD-B", "boAt", 2, old), ("NEW-A1", "Plum", 1, new),
                ("NEW-A2", "Plum", 2, new), ("NEW-A3", "Plum", 1, new), ("NEW-B", "boAt", 1, new)]):
            w.fake.add(awb, brand=brand, attempt_no=attempt, attempted_at=at, customer=person(n))
        await worker.sweep()
        await worker.contact()
        assert sorted(await cases(w)) == ["NEW-A1", "NEW-A2", "NEW-A3", "NEW-B"]
        worker.settings = replace(worker.settings, max_open_cases=6)
        assert await worker.contact() == 2
        assert sorted(await cases(w))[-2:] == ["OLD-A", "OLD-B"]

    run(empty_database, scenario)


def test_a_full_backlog_leaves_room_for_a_new_failure(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        worker, clock = worker_for(w)  # 50 places, and at most 10 of them for failures over a day old
        w.service.now = clock
        old = (clock() - timedelta(days=3)).isoformat()
        for n in range(30):
            w.fake.add(f"OLD{n:02d}", attempted_at=old, customer=person(n))
        clock.forward(minutes=11)
        await unused(w, worker, clock, 1)
        assert len(await cases(w)) == 10
        w.fake.add("NEW1", attempted_at=clock().isoformat(), customer=person(99))
        clock.forward(seconds=(worker.next_sweep - clock()).total_seconds())  # the next pickup
        await worker.unattended()
        assert "NEW1" in await cases(w) and len(await cases(w)) == 11

    run(empty_database, scenario)
