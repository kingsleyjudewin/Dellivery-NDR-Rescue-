import asyncio
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app.tms.writer import Writer, create, encode, idempotency_key
from tests.fake_tms import FakeTms
from tests.helpers import database, make_case, no_sleep, query, tms_for

SLOT = {"date": "2026-12-26", "slot": "evening"}


def soon():
    return time.monotonic() + 30


async def new_write(pool, case_id, number="1", awb="AWB1", action="reattempt", body=SLOT, decision_no=1):
    async with pool.connection() as conn, conn.transaction():
        return await create(conn, tenant_id="t", case_id=case_id, ndr_id=number, awb=awb, action=action,
                            body=body, decision_no=decision_no)


def run_one(url, faults=(), action="reattempt", body=SLOT, keys_dedupe=True, ignore_keys=False, read_faults=()):
    """One write against the fake TMS. Returns (result, fake, events, attempts)."""
    fake = FakeTms(ignore_keys=ignore_keys)
    fake.add("AWB1")
    fake.write_faults.extend(faults)
    fake.read_faults.extend(read_faults)

    async def go():
        async with database(url) as pool, tms_for(fake) as tms:
            case_id = await make_case(pool)
            write_id = await new_write(pool, case_id, action=action, body=body)
            result = await Writer(pool, keys_dedupe, sleep=no_sleep).run(tms, write_id, soon())
            events = [r[0] for r in await query(pool, "SELECT type FROM events ORDER BY id")]
            attempts = (await query(pool, "SELECT attempts FROM tms_writes"))[0][0]
            return result, fake, events, attempts

    return asyncio.run(go())


def test_the_key_and_bytes_depend_only_on_the_decision():
    reordered = {"slot": "evening", "date": "2026-12-26"}
    assert encode(SLOT) == encode(reordered)
    key = idempotency_key("t", "1", "reattempt", SLOT, 1)
    assert key == idempotency_key("t", "1", "reattempt", reordered, 1)
    assert key != idempotency_key("t", "1", "reattempt", SLOT, 2)


def test_success_is_read_back_and_verified(empty_database):
    result, fake, events, attempts = run_one(empty_database)
    assert (result.status, fake.booked(), attempts) == ("verified", 1, 1)
    assert events == ["write_requested", "write_attempted", "write_acknowledged", "write_verified"]


@pytest.mark.parametrize("faults", [["500"], ["timeout"], ["lost"], ["429"], ["500", "429", "lost"]])
def test_faults_end_in_exactly_one_booking(empty_database, faults):
    result, fake, events, _ = run_one(empty_database, faults)
    assert (result.status, fake.booked()) == ("verified", 1)


def test_lost_response_shows_on_the_timeline(empty_database):
    _, _, events, _ = run_one(empty_database, ["lost"])
    assert events[1:] == ["write_attempted", "write_unknown", "write_attempted", "write_acknowledged", "write_verified"]


def test_409_after_a_lost_success_is_settled_by_reading(empty_database):
    result, fake, _, _ = run_one(empty_database, ["lost_then_409"])
    assert (result.status, fake.booked()) == ("verified", 1)


def test_a_refusal_on_the_first_try_is_rejected_with_its_code(empty_database):
    body = {"line1": "1 Road", "landmark": "park", "city": "Mumbai", "pincode": "560001"}
    result, _, events, _ = run_one(empty_database, action="address", body=body)
    assert (result.status, result.error) == ("rejected", "NOT_SERVICEABLE") and events[-1] == "write_rejected"


def test_429_leaves_the_write_as_unsent(empty_database):
    fake = FakeTms()
    fake.add()
    fake.write_faults.append("429")  # Retry-After: 2, which is past the deadline below

    async def go():
        async with database(empty_database) as pool, tms_for(fake) as tms:
            write_id = await new_write(pool, await make_case(pool))
            return await Writer(pool, sleep=no_sleep).run(tms, write_id, time.monotonic() + 1)

    assert asyncio.run(go()).status == "pending"
    assert fake.booked() == 0


def test_an_outage_leaves_the_write_unknown_for_the_worker(empty_database):
    fake = FakeTms()
    fake.add()
    fake.write_faults.extend(["timeout"] * 1000)

    async def go():
        async with database(empty_database) as pool, tms_for(fake) as tms:
            write_id = await new_write(pool, await make_case(pool))
            result = await Writer(pool).run(tms, write_id, time.monotonic() + 0.4)
            due = await query(pool, "SELECT next_try_at <= now() FROM tms_writes")
            return result, due[0][0]

    result, due = asyncio.run(go())
    assert result.status == "unknown" and due


def test_reads_that_disagree_after_success_go_to_review(empty_database):
    fake = FakeTms()
    fake.add()

    async def go():
        async with database(empty_database) as pool, tms_for(fake) as tms:
            write_id = await new_write(pool, await make_case(pool))
            real = tms.get_shipment

            async def stale(awb, deadline, background=False, **_priority):
                return (await real(awb, deadline)) | {"next_attempt": None}

            tms.get_shipment = stale
            return await Writer(pool, sleep=no_sleep).run(tms, write_id, soon() + 60)

    assert asyncio.run(go()).status == "manual_review"


@pytest.mark.parametrize("ignore_keys", [False, True], ids=["keys honoured", "keys ignored"])
def test_100_lost_responses_give_100_single_bookings(empty_database, ignore_keys):
    fake = FakeTms(ignore_keys=ignore_keys)

    async def go():
        async with database(empty_database) as pool, tms_for(fake) as tms:
            writer = Writer(pool, keys_dedupe=not ignore_keys, sleep=no_sleep)
            statuses = []
            for n in range(100):
                awb = f"AWB{n}"
                fake.add(awb)
                write_id = await new_write(pool, await make_case(pool, str(n), awb), str(n), awb)
                fake.write_faults.append("lost")
                statuses.append((await writer.run(tms, write_id, soon())).status)
            return statuses

    statuses = asyncio.run(go())
    assert statuses == ["verified"] * 100
    assert [fake.booked(f"AWB{n}") for n in range(100)] == [1] * 100


def test_without_key_support_an_unknown_booking_is_never_resent(empty_database):
    result, fake, _, attempts = run_one(empty_database, ["timeout"], keys_dedupe=False, ignore_keys=True)
    assert (result.status, fake.booked(), attempts) == ("manual_review", 0, 1)
    assert [m for m, _ in fake.calls].count("POST") == 1


def test_a_changed_booking_replaces_the_old_one_and_the_same_one_writes_nothing(empty_database):
    async def go():
        async with database(empty_database) as pool:
            case_id = await make_case(pool)
            first = await new_write(pool, case_id)
            async with pool.connection() as conn:
                await conn.execute("UPDATE tms_writes SET status='verified'")
            same = await new_write(pool, case_id, decision_no=2)
            changed = await new_write(pool, case_id, body=SLOT | {"slot": "morning"}, decision_no=3)
            live = await query(pool, "SELECT id FROM tms_writes WHERE replaced_at IS NULL")
            return first, same, changed, [r[0] for r in live]

    first, same, changed, live = asyncio.run(go())
    assert same == first and changed != first and live == [changed]


def test_killing_the_process_mid_write_leaves_a_recoverable_record(empty_database):
    fake = FakeTms()
    fake.add()
    received = threading.Event()

    def hold():  # the change is made; the answer is held while the client dies
        received.set()
        time.sleep(3)

    server = fake.serve(after_apply=hold)

    async def prepare():
        async with database(empty_database) as pool:
            return await new_write(pool, await make_case(pool))

    async def recover(write_id):
        async with database(empty_database) as pool, tms_for(fake) as tms:
            left = (await query(pool, "SELECT status, attempts FROM tms_writes"))[0]
            result = await Writer(pool, sleep=no_sleep).run(tms, write_id, soon())
            return left, result

    write_id = asyncio.run(prepare())
    child = subprocess.Popen(
        [sys.executable, "-m", "tests.kill_child", empty_database, f"http://127.0.0.1:{server.server_port}", str(write_id)],
        cwd=Path(__file__).parents[1])
    try:
        assert received.wait(20), "the write never reached the TMS"
        os.kill(child.pid, signal.SIGKILL)
        assert child.wait() == -signal.SIGKILL
        left, result = asyncio.run(recover(write_id))
    finally:
        child.kill()
        server.shutdown()
    assert left == ("unknown", 1)
    assert (result.status, fake.booked()) == ("verified", 1)
