import asyncio
import logging
import time

import pytest

from app.tms.client import TmsClient, TmsKeyRefused, TmsUnavailable
from app.tms.limiter import Limiter
from app.tms.verify import allows_change, shows
from tests.fake_tms import FakeTms
from tests.helpers import tms_for


class Clock:
    now = 0.0

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.now += seconds


def test_never_more_than_28_calls_in_any_60_seconds():
    clock = Clock()
    limiter = Limiter(clock=clock, sleep=clock.sleep)
    times = []

    async def go():
        for _ in range(100):
            assert await limiter.acquire("t", deadline=10**6)
            times.append(clock.now)

    asyncio.run(go())
    assert all(times[i + 28] - times[i] >= 60 for i in range(len(times) - 28))


def test_background_work_gets_12_and_customers_the_rest():
    clock = Clock()
    limiter = Limiter(clock=clock, sleep=clock.sleep)

    async def go():
        background = [await limiter.acquire("t", deadline=0, background=True) for _ in range(20)]
        customers = [await limiter.acquire("t", deadline=0) for _ in range(20)]
        return sum(background), sum(customers)

    assert asyncio.run(go()) == (12, 16)


def test_near_the_limit_only_calls_a_customer_waits_on_go_out():
    clock = Clock()
    limiter = Limiter(clock=clock, sleep=clock.sleep)

    async def go():
        for _ in range(20):
            assert await limiter.acquire("t", clock() + 0)
        assert not await limiter.acquire("t", clock() + 0, background=True)  # the worker waits
        assert not await limiter.acquire("t", clock() + 0, can_wait=True)  # and so does a read-back
        for _ in range(8):
            assert await limiter.acquire("t", clock() + 0)  # writes still go
        assert limiter.wait_time("t", background=True) == 60 and not await limiter.acquire("t", clock() + 0)
        assert await limiter.acquire("t", clock() + 61, background=True)

    asyncio.run(go())


def test_retry_after_pauses_the_key_only():
    clock = Clock()
    limiter = Limiter(clock=clock, sleep=clock.sleep)
    limiter.pause("t", 45)
    assert (limiter.wait_time("t"), limiter.wait_time("other")) == (45, 0)


def call(fake, method, *args, key="test-key"):
    async def go():
        async with tms_for(fake, key) as tms:
            return await getattr(tms, method)(*args, time.monotonic() + 30)

    TmsClient.pincode_cache.clear()
    return asyncio.run(go())


def test_reads_retry_faults_and_follow_retry_after():
    fake = FakeTms()
    fake.add()
    fake.read_faults.extend(["500", "429", "timeout"])
    assert call(fake, "get_ndr", "AWB1")["awb"] == "AWB1"
    assert len(fake.calls) == 4


def test_read_results():
    fake = FakeTms()
    assert call(fake, "get_ndr", "NOPE") is None
    assert call(fake, "get_shipment", "NOPE") is None
    assert call(fake, "get_pincode", "560038") is True
    assert call(fake, "get_pincode", "560001") is False
    with pytest.raises(TmsKeyRefused):
        call(fake, "get_ndr", "AWB1", key="wrong")


def test_an_outage_is_reported():
    fake = FakeTms()
    fake.read_faults.extend(["500"] * 100)

    async def go():
        async with tms_for(fake) as tms:
            await tms.get_shipment("AWB1", time.monotonic() + 0.05)

    with pytest.raises(TmsUnavailable):
        asyncio.run(go())


def test_logs_hold_no_key_awb_or_pincode(caplog):
    fake = FakeTms(key="secret-key-value")
    fake.add("AWB-PRIVATE")
    with caplog.at_level(logging.INFO, logger="app.tms"):
        call(fake, "get_shipment", "AWB-PRIVATE", key="secret-key-value")
        call(fake, "get_pincode", "560038", key="secret-key-value")
    assert caplog.text and not any(s in caplog.text for s in ("secret-key-value", "AWB-PRIVATE", "560038"))


def test_read_back_rules():
    shipment = {"status": "NDR", "opted_out": False, "payment_mode": "PREPAID_PENDING", "next_attempt": None,
                "address": {"line1": "a", "landmark": "b", "city": "c", "pincode": "400021"}}
    assert shows("prepaid", {"mode": "prepaid"}, shipment)
    assert shows("address", shipment["address"], shipment)
    assert not shows("reattempt", {"date": "2026-12-26", "slot": "evening"}, shipment)
    assert allows_change(shipment)
    assert not allows_change(shipment | {"status": "RTO_CONFIRMED"})
    assert not allows_change(shipment | {"opted_out": True})
