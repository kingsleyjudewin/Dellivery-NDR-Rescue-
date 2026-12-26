"""The worker, with the clock passed in: nothing here waits for a timer."""
import asyncio
from datetime import datetime, timedelta

from app.agent.dates import IST
from app.agent.replies import TEMPLATES
from app.cases import store
from app.config import Settings
from app.worker import Worker
from tests.gold import gold_rows
from tests.service_world import MONDAY, world

BOOKED = "Booked. We will attempt delivery on Tuesday 22 December, evening."


class Clock:
    offset = timedelta()

    def __call__(self):
        return datetime.now(IST) + self.offset

    def forward(self, **amount):
        self.offset += timedelta(**amount)


def worker_for(w, **settings):
    values = dict(database_url="", llm_api_key="", encryption_key="", pii_pepper="", desk_contact="") | settings
    clock = Clock()
    return Worker(w.service, Settings(**values), "t", clock), clock


def run(url, scenario):
    async def go():
        async with world(url) as w:
            await scenario(w)

    asyncio.run(go())


async def templates(w, case):
    return [t for (t,) in await w.rows("SELECT template FROM messages WHERE case_id=%s AND sender='agent' ORDER BY id", (case,))]


async def remind_then_desk(w, worker, clock, cases):
    clock.forward(minutes=44)
    await worker.timers()
    assert not ["reminder" for c in cases if "reminder" in await templates(w, c)]
    clock.forward(minutes=2)
    await worker.timers()
    await worker.timers()
    for case in cases:
        assert (await templates(w, case)).count("reminder") == 1
        assert await w.stage(case) == ("awaiting_customer", "agent", None)
    clock.forward(minutes=46)
    await worker.timers()
    for case in cases:
        assert await w.stage(case) == ("awaiting_customer", "human", None)
        assert (await w.rows("SELECT handoff_reason FROM cases WHERE id=%s", (case,)))[0][0] == "no_reply"
    clock.forward(days=1)
    await worker.timers()
    assert [(await templates(w, c)).count("reminder") for c in cases] == [1] * len(cases)


def test_the_21_silent_gold_conversations_get_one_reminder_then_the_desk(empty_database):
    silent = [row for row in gold_rows() if not row["customer_turns"]]
    assert len(silent) == 21

    async def scenario(w):
        worker, clock = worker_for(w)
        cases = [(await w.start(f"AWB{n}", row["reason_code"]))[0] for n, row in enumerate(silent)]
        clock.forward(minutes=44)
        await worker.timers()
        assert await w.rows("SELECT count(*) FROM messages WHERE template='reminder'") == [(0,)]
        clock.forward(minutes=2)
        for _ in range(3):  # 20 a round
            await worker.timers()
        assert await w.rows("SELECT count(*), count(DISTINCT case_id) FROM messages WHERE template='reminder'") == [(21, 21)]
        clock.forward(minutes=46)
        for _ in range(3):
            await worker.timers()
        assert await w.rows("SELECT owner, handoff_reason, count(*) FROM cases GROUP BY 1, 2") == [("human", "no_reply", 21)]

    run(empty_database, scenario)


def test_one_reminder_repeats_the_question_then_the_desk(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        case, opening = await w.start()
        await remind_then_desk(w, worker, clock, [case])
        texts = [b for (b,) in await w.rows("SELECT body FROM messages WHERE case_id=%s ORDER BY id", (case,))]
        assert texts[-1] == opening[1] and "Plum" in texts[-2]

    run(empty_database, scenario)


def test_no_reminder_in_quiet_hours_or_after_stop(empty_database):
    async def scenario(w):
        hour = datetime.now(IST).hour
        quiet, clock = worker_for(w, quiet_hours=(hour, (hour + 3) % 24))
        case, _ = await w.start()
        stopped, _ = await w.start("AWB2")
        await w.say(stopped, "STOP")
        clock.forward(minutes=46)
        await quiet.timers()
        assert "reminder" not in await templates(w, case)
        clock.forward(hours=3)
        await quiet.timers()
        assert "reminder" in await templates(w, case) and "reminder" not in await templates(w, stopped)

    run(empty_database, scenario)


def test_an_unanswered_write_is_settled_and_the_customer_told(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        w.fake.write_faults.extend(["timeout"] * 10_000)
        await w.say(case, "yes", budget=0.3)
        w.fake.write_faults.clear()
        clock.forward(seconds=5)
        await worker.tick()
        assert w.fake.booked() == 1
        assert await w.stage(case) == ("closed", "agent", "reattempt")
        assert (await w.rows("SELECT body FROM messages WHERE case_id=%s ORDER BY id DESC LIMIT 1", (case,)))[0][0] == BOOKED
        await worker.tick()
        assert (await templates(w, case)).count("done_reattempt") == 1

    run(empty_database, scenario)


async def confirmed_but_not_sent(w):
    """As if the process died right after saving the customer's yes."""
    case, _ = await w.start()
    await w.say(case, "tomorrow evening")
    row = await store.newest(w.pool, case)
    await store.begin_write(w.pool, row, action="reattempt", body={"date": "2026-12-22", "slot": "evening"},
                            draft=row["draft"])
    return case


def test_a_crash_before_sending_is_recovered(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        case = await confirmed_but_not_sent(w)
        await worker.retry_writes()
        assert w.fake.booked() == 0  # not yet due: the request might still be running
        clock.forward(seconds=121)
        await worker.tick()
        assert w.fake.booked() == 1 and await w.stage(case) == ("closed", "agent", "reattempt")

    run(empty_database, scenario)


def test_a_crash_before_replying_is_recovered(empty_database):
    async def scenario(w):
        worker, _ = worker_for(w)
        case = await confirmed_but_not_sent(w)
        await w.rows("UPDATE tms_writes SET status='verified' RETURNING 1")
        await worker.settle_cases()
        assert await w.stage(case) == ("closed", "agent", "reattempt")
        assert (await templates(w, case))[-1] == "done_reattempt"

    run(empty_database, scenario)


def test_a_case_a_request_is_working_on_is_left_alone(empty_database):
    async def scenario(w):
        worker, _ = worker_for(w)
        case = await confirmed_but_not_sent(w)
        await w.rows("UPDATE tms_writes SET status='verified' RETURNING 1")
        first = await store.first_in_chain(w.pool, case)
        await store.lease(w.pool, first, 0)
        await worker.settle_cases()
        assert (await w.stage(case))[0] == "executing"

    run(empty_database, scenario)


def test_after_30_minutes_an_unsettled_write_goes_to_the_desk(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        case = await confirmed_but_not_sent(w)
        w.fake.write_faults.extend(["500"] * 10_000)
        w.service.writer.clock = lambda: 10**9  # no time for in-call retries
        clock.forward(minutes=31)
        await worker.tick()
        assert await w.rows("SELECT status FROM tms_writes") == [("manual_review",)]
        assert await w.stage(case) == ("executing", "human", None)

    run(empty_database, scenario)


def test_a_booking_whose_date_has_passed_is_never_sent(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)  # the booking is for Tuesday 22 December, evening
        case = await confirmed_but_not_sent(w)
        clock.forward(days=1)  # as after a long sleep: the write is due
        w.service.now = lambda: MONDAY + timedelta(days=30)  # and its date has passed
        await worker.tick()
        assert w.fake.booked() == 0
        assert await w.rows("SELECT status, attempts FROM tms_writes") == [("manual_review", 0)]
        assert (await w.stage(case))[1] == "human"

    run(empty_database, scenario)


def test_the_sweep_finds_new_ndrs_second_attempts_first_within_the_cap(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        for n in range(60):
            w.fake.add(f"AWB{n:02d}", attempt_no=2 if n >= 55 else 1, brand="Other" if n == 59 else "Plum",
                       customer={"name": "Test", "phone": f"90000000{n:02d}", "preferred_language": None})
        worker, clock = worker_for(w, max_open_cases=7, pilot_brands=("Plum",))
        await worker.sweep()
        await worker.contact()
        assert await w.rows("SELECT count(*) FROM cases") == [(0,)]  # one page seen: not yet a full sweep
        await worker.sweep()
        for _ in range(3):
            await worker.contact()
        opened = [a for (a,) in await w.rows("SELECT awb FROM cases ORDER BY awb")]
        assert opened == ["AWB00", "AWB01", "AWB02", "AWB55", "AWB56", "AWB57", "AWB58"]  # AWB59 is another brand
        assert await w.rows("SELECT count(*) FROM ndrs") == [(60,)]
        clock.forward(minutes=6)
        await worker.sweep()
        await worker.sweep()
        await worker.contact()
        assert await w.rows("SELECT count(*), count(DISTINCT ndr_id) FROM cases") == [(7, 7)]
        assert [len(await templates(w, c)) for (c,) in await w.rows("SELECT id FROM cases")] == [2] * 7

    run(empty_database, scenario)


def test_silent_cases_handed_to_the_desk_do_not_block_new_contact(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        for n in range(60):
            w.fake.add(f"AWB{n:02d}", customer={"name": "Test", "phone": f"90000000{n:02d}", "preferred_language": None})
        worker, clock = worker_for(w)  # the default limit, 50
        await worker.sweep()
        await worker.sweep()
        for _ in range(12):  # 5 a round
            await worker.contact()
        assert await w.rows("SELECT count(*) FROM cases") == [(50,)]
        for minutes in (46, 46):  # a reminder, then the desk
            clock.forward(minutes=minutes)
            for _ in range(3):
                await worker.timers()
        assert await w.rows("SELECT owner, handoff_reason, count(*) FROM cases GROUP BY 1, 2") == [("human", "no_reply", 50)]
        await worker.contact()
        await worker.contact()
        assert await w.rows("SELECT owner, count(*) FROM cases GROUP BY 1 ORDER BY 1") == [("agent", 10), ("human", 50)]

    run(empty_database, scenario)


def test_old_data_is_purged_but_opt_outs_stay(empty_database):
    async def scenario(w):
        worker, clock = worker_for(w)
        case, _ = await w.start(reason="ADDRESS_ISSUE")
        await w.say(case, "Flat 4B, Rose Apartments, near City Park, 560038")
        await w.say(case, "yes")
        other, _ = await w.start("AWB2")
        await w.say(other, "STOP")
        await w.rows("UPDATE tenants SET tms_key_enc='x', key_expires_at=now() + interval '7 days' RETURNING 1")
        await worker.purge()
        assert await w.rows("SELECT count(*) FROM ndrs WHERE pii_enc IS NOT NULL") == [(2,)]
        clock.forward(days=31)
        await worker.purge()
        assert await w.rows("SELECT count(*) FROM ndrs WHERE pii_enc IS NOT NULL") == [(0,)]
        assert await w.rows("SELECT DISTINCT body FROM messages") == [("(deleted)",)]
        assert await w.rows("SELECT body FROM tms_writes WHERE action='address'") == [({},)]
        assert await w.rows("SELECT tms_key_enc FROM tenants") == [(None,)]
        assert await w.rows("SELECT count(*) FROM opt_outs") == [(1,)]

    run(empty_database, scenario)


def test_only_one_worker_runs(empty_database, monkeypatch):
    monkeypatch.setattr("app.worker.TICK_SECONDS", 0.02)

    async def scenario(w):
        first, _ = worker_for(w)
        second, _ = worker_for(w)
        for worker in (first, second):
            worker.swept_once, worker.next_sweep = True, worker.now() + timedelta(days=1)
        tasks = [asyncio.create_task(first.run())]
        await asyncio.sleep(0.3)
        tasks.append(asyncio.create_task(second.run()))
        await asyncio.sleep(0.3)
        assert first.last_run and second.last_run is None
        tasks[0].cancel()
        await asyncio.sleep(0.5)
        assert second.last_run  # it takes over
        tasks[1].cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    run(empty_database, scenario)


def test_an_idle_worker_leaves_the_database_alone(empty_database, monkeypatch):
    monkeypatch.setattr("app.worker.TICK_SECONDS", 0.02)

    async def scenario(w):
        worker, clock = worker_for(w)
        await w.start()
        assert timedelta(minutes=40) < await worker.sleep_time() <= timedelta(minutes=45)  # the reminder
        used = []
        real = w.pool.connection
        monkeypatch.setattr(w.pool, "connection", lambda *a, **k: used.append(1) or real(*a, **k))
        clock.forward(minutes=11)
        task = asyncio.create_task(worker.run())
        await asyncio.sleep(0.3)
        first = len(used)
        await asyncio.sleep(0.3)
        assert len(used) == first and worker.next_sweep  # one round and one read of the TMS, then silence
        worker.touch()
        await asyncio.sleep(0.3)
        assert len(used) > first and worker.swept_once
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    run(empty_database, scenario)


def test_the_reply_comes_first_and_the_worker_reads_back(empty_database):
    async def scenario(w):
        w.service.writer.defer_read_back = True
        worker, clock = worker_for(w)
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        assert (await w.say(case, "yes")) == [BOOKED]
        assert await w.rows("SELECT status FROM tms_writes") == [("acknowledged",)]
        clock.forward(seconds=1)
        await worker.retry_writes()
        assert await w.rows("SELECT status FROM tms_writes") == [("verified",)] and w.fake.booked() == 1

    run(empty_database, scenario)


def test_a_booking_changed_before_its_read_back_raises_no_alarm(empty_database):
    async def scenario(w):
        w.service.writer.defer_read_back = True
        worker, clock = worker_for(w)
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        await w.say(case, "yes")
        await w.say(case, "tomorrow morning")
        await w.say(case, "yes")
        clock.forward(minutes=31)
        await worker.retry_writes()
        statuses = await w.rows("SELECT status, body->>'slot' FROM tms_writes ORDER BY created_at")
        assert statuses == [("acknowledged", "evening"), ("verified", "morning")]

    run(empty_database, scenario)

