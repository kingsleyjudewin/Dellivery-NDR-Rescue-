"""A service wired to a real database and the fake TMS, with a scripted LLM."""
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
from cryptography.fernet import Fernet

from app.agent.dates import IST
from app.agent.rules import Understanding
from app.cases.service import Service, deadline_in
from app.crypto import Crypto
from app.tms.client import TmsClient, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer
from tests.fake_tms import FakeTms, Lost
from tests.helpers import database, no_sleep, query

MONDAY = datetime(2026, 12, 21, 11, 0, tzinfo=IST)


def label(intent="unclear", day="none", slot="none", language="unknown", question="none"):
    return Understanding(intent=intent, day=day, day_of_month=None, slot=slot, question=question,
                         language=language, abusive=False)


class Script:
    """Answers each LLM call from the table; records what was sent."""

    def __init__(self):
        self.answers = {"tomorrow evening": label("reschedule", "tomorrow", "evening"),
                        "tomorrow morning": label("reschedule", "tomorrow", "morning"),
                        "send it back": label("refuse")}
        self.seen = []
        self.hold: asyncio.Event | None = None
        self.started = asyncio.Event()
        self.running = self.most_at_once = 0

    async def __call__(self, *, masked, **context):
        self.seen.append(masked)
        self.running += 1
        self.most_at_once = max(self.most_at_once, self.running)
        self.started.set()
        await (self.hold.wait() if self.hold else asyncio.sleep(0.01))
        self.running -= 1
        return self.answers.get(masked, label())


class World:
    def __init__(self, pool, service, fake, script, gate):
        self.pool, self.service, self.fake, self.script, self.gate = pool, service, fake, script, gate

    async def start(self, awb="AWB1", reason="CUSTOMER_NOT_REACHABLE", **ndr):
        if awb not in self.fake.ndrs:
            self.fake.add(awb, reason, **ndr)
        return await self.service.start_case("t", awb, deadline_in(30))

    async def say(self, case_id, text, client_id=None, budget=30):
        return await self.service.handle_message(case_id, text, deadline_in(budget), client_id)

    async def rows(self, sql, args=()):
        return await query(self.pool, sql, args)

    async def stage(self, case_id):
        return (await self.rows("SELECT stage, owner, outcome FROM cases WHERE id=%s", (case_id,)))[0]


class Gate:
    """Holds TMS writes until released, so a test can act while one is in progress."""

    def __init__(self):
        self.closed: asyncio.Event | None = None
        self.after_apply = False  # hold the answer, after the TMS has already made the change
        self.arrived = asyncio.Event()


@asynccontextmanager
async def world(url, **fake_options):
    fake, script, gate = FakeTms(**fake_options), Script(), Gate()

    async def handler(request):
        held = bool(gate.closed) and request.method == "POST" and not gate.arrived.is_set()
        if held and not gate.after_apply:
            gate.arrived.set()
            await gate.closed.wait()
        try:
            status, data, headers = fake.handle(request.method, str(request.url), request.headers, request.content)
        except Lost:
            raise httpx.ReadTimeout("lost", request=request)
        if held and gate.after_apply:
            gate.arrived.set()
            await gate.closed.wait()
        return httpx.Response(status, json=data, headers=headers)

    async with database(url) as pool, new_http_client("http://tms.test", httpx.MockTransport(handler)) as http:
        client = TmsClient(http, "t", "test-key", Limiter(limit=10**6), sleep=no_sleep)
        TmsClient.pincode_cache.clear()

        async def tms_for(_tenant):
            return client

        service = Service(pool, Crypto(Fernet.generate_key().decode(), "pepper"), Writer(pool, sleep=no_sleep),
                          tms_for, script, lambda: MONDAY, "the Dellivery help desk", tms_for)
        yield World(pool, service, fake, script, gate)
