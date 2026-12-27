"""Work that happens outside a request: unsettled writes, reminders, new NDRs and purging (ARCHITECTURE.md).

One instance runs at a time, held by an advisory lock. It works every few seconds while someone is using the
app. When idle it holds no connection: it reads the TMS for new NDRs every SWEEP_PAUSE, and touches the database
only when one is new or a timer is due, so a free database can sleep. Every "is it due?" compares against the clock
passed in, so tests move the clock instead of waiting. Stage changes still go through cases/store.py.
"""
import asyncio
import logging
import time
from datetime import date, datetime, timedelta

from psycopg.rows import dict_row

from app.agent.dates import fit_date, to_ist
from app.agent.rules import Reply
from app.cases import store
from app.cases.service import Service
from app.config import Settings
from app.tms.client import TmsError, TmsKeyRefused

log = logging.getLogger("app.worker")

LOCK = 727_002
TICK_SECONDS = 5
SWEEP_PAUSE = timedelta(minutes=20)  # from the start of one pass over the open NDRs to the next
RETRY_PAUSE = timedelta(minutes=2)  # after a pass the TMS would not complete
RECENT = timedelta(hours=24)  # these failures are contacted before older ones
PURGE_EVERY = timedelta(hours=1)
GIVE_UP_AFTER = timedelta(minutes=30)
STUCK_AFTER = timedelta(minutes=5)
JOB_SECONDS = 40  # time budget for one write or one page
SCAN_PAGE_SECONDS = 120  # nobody is waiting, and background reads may queue for a minute
SCAN_FAILURES, SCAN_BACKOFF = 5, 5  # pages failed in a row before giving up, and the seconds between tries
KEPT_DAYS = 30
IDLE_AFTER = timedelta(minutes=10)  # this long without a request and the worker stops polling
IDLE_SLEEP = (timedelta(minutes=5), timedelta(hours=6))  # shortest and longest sleep while idle

# An accepted write that a later booking, address or return has overtaken: the shipment no longer shows it,
# and the later write is the one to read back.
OVERTAKEN = """(w.status='acknowledged' AND EXISTS (SELECT 1 FROM tms_writes n WHERE n.tenant_id=w.tenant_id
    AND n.ndr_id=w.ndr_id AND n.created_at > w.created_at AND n.action IN (w.action, 'rto') AND n.status <> 'rejected'))"""

NEXT_DUE = ("""SELECT least(
    (SELECT min(next_action_at) FROM cases WHERE stage IN ('awaiting_customer','awaiting_confirmation') AND owner='agent'),
    (SELECT min(next_try_at) FROM tms_writes w WHERE status IN ('pending','unknown','acknowledged') AND NOT """
            + OVERTAKEN + ")) AS at")

PURGE = (
    "UPDATE tenants SET tms_key_enc=NULL WHERE key_expires_at < %(now)s",
    """UPDATE ndrs n SET pii_enc=NULL WHERE pii_enc IS NOT NULL AND n.fetched_at < %(old)s AND NOT EXISTS
       (SELECT 1 FROM cases c WHERE c.tenant_id=n.tenant_id AND c.ndr_id=n.ndr_id
        AND (c.closed_at IS NULL OR c.closed_at >= %(old)s))""",
    "UPDATE messages SET body='(deleted)' WHERE created_at < %(old)s AND body <> '(deleted)'",
    "UPDATE tms_writes SET body='{}' WHERE action='address' AND body <> '{}' AND updated_at < %(old)s",
    "DELETE FROM llm_calls WHERE created_at < %(old)s",
)


class Worker:
    def __init__(self, service: Service, settings: Settings, desk_tenant: str, now):
        self.service, self.settings, self.tenant, self.now = service, settings, desk_tenant, now
        self.pool, self.background = service.pool, service.background
        self.last_run: datetime | None = None
        self.page, self.next_sweep, self.swept_once, self.next_purge = 1, None, False, None
        self.known: set[str] | None = None  # NDR ids already stored, read once
        self.pass_started, self.due_at, self.missed = None, None, False
        self.last_request, self.wake = now(), asyncio.Event()

    def touch(self) -> None:
        """A request arrived: start polling again."""
        self.last_request = self.now()
        self.wake.set()

    def idle(self) -> bool:
        return self.now() - self.last_request >= IDLE_AFTER

    async def run(self) -> None:
        """Until cancelled. A second instance waits for the lock and does nothing."""
        while True:
            pause = timedelta(seconds=TICK_SECONDS)
            try:
                pause = await (self.unattended() if self.idle() else self._attended())
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("worker stopped; retrying")
            self.wake.clear()
            try:  # a request ends the sleep early
                await asyncio.wait_for(self.wake.wait(), pause.total_seconds())
            except TimeoutError:
                pass

    async def _attended(self) -> timedelta:
        sleep = await self._hold_lock_and_work()
        if sleep is None:  # another instance holds the lock
            return timedelta(seconds=TICK_SECONDS)
        self.due_at = self.now() + sleep
        return self._until_next()

    async def unattended(self) -> timedelta:
        """One idle round. Returns how long to sleep."""
        found = await self.scan() if self._scan_due() else 0
        if found or self.due_at is None or self.due_at <= self.now():
            self.due_at = self.now() + SWEEP_PAUSE  # if anything below fails
            async with self.pool.connection() as holder:
                if (await (await holder.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,))).fetchone())[0]:
                    try:
                        await self.tick()
                        self.missed = False
                        while await self.contact():  # every free place, five at a time
                            pass
                        due = self.now() + await self.sleep_time()
                        self.due_at = min(due, self.now() + SWEEP_PAUSE) if self.missed or self._quiet() else due
                    finally:
                        await holder.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        return self._until_next()

    def _until_next(self) -> timedelta:
        soonest = min(at for at in (self.due_at, self.next_sweep or self.now()) if at)
        return max(timedelta(seconds=1), soonest - self.now())

    def _scan_due(self) -> bool:
        return self.next_sweep is None or self.now() >= self.next_sweep

    async def scan(self) -> int:
        """A whole pass over the open NDRs, within the background limit. Returns how many were new."""
        new = failures = 0
        while self._scan_due():
            try:
                new += await self.sweep(SCAN_PAGE_SECONDS)
                failures = 0
            except TmsKeyRefused:
                log.warning("scan: the TMS refused the key")
                self.next_sweep = self.now() + SWEEP_PAUSE
            except TmsError as error:
                log.warning("scan: TMS %s", type(error).__name__)
                failures += 1
                if failures == SCAN_FAILURES:
                    self.next_sweep = self.now() + RETRY_PAUSE  # the page is kept
                else:
                    await asyncio.sleep(SCAN_BACKOFF)
            else:
                if self.page == 1 or not self.idle():  # done, or someone arrived: ticks finish the pass
                    break
        return new

    async def _hold_lock_and_work(self) -> timedelta | None:
        """Ticks while the app is in use. Returns how long to sleep once it is idle."""
        async with self.pool.connection() as holder:
            if not (await (await holder.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,))).fetchone())[0]:
                return None
            try:
                while True:
                    await self.tick()
                    if self.idle():
                        return await self.sleep_time()
                    await asyncio.sleep(TICK_SECONDS)
                    await holder.execute("SELECT 1")  # lost connection means lost lock: start again
            finally:
                if not holder.closed:
                    await holder.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))

    async def sleep_time(self) -> timedelta:
        """Until the next reminder, handoff or write retry, within IDLE_SLEEP."""
        shortest, longest = IDLE_SLEEP
        due = (await self._rows(NEXT_DUE))[0]["at"]
        return longest if due is None else min(longest, max(shortest, due - self.now()))

    async def tick(self) -> None:
        """One round. A failing job is logged and does not stop the others."""
        looking = () if self.idle() else (self.sweep, self.contact)  # new NDRs wait until someone is here
        for job in (self.retry_writes, self.settle_cases, self.timers, *looking, self.purge):
            try:
                await job()
            except TmsError as error:
                log.warning("%s: TMS %s", job.__name__, type(error).__name__)
            except Exception:
                log.exception("job %s failed", job.__name__)
        self.last_run = self.now()

    async def _rows(self, sql: str, args=()) -> list[dict]:
        async with self.pool.connection() as conn:
            return await (await conn.cursor(row_factory=dict_row).execute(sql, args)).fetchall()

    async def _with_lease(self, case_id, work) -> None:
        """Skip a case a request is busy with: it will reply itself."""
        first = await store.first_in_chain(self.pool, case_id)
        token = await store.lease(self.pool, first, time.monotonic())
        if token is None:
            return
        try:
            case = await store.newest(self.pool, case_id)
            if case["id"] == case_id:
                await work(case)
        finally:
            await store.release(self.pool, first, token)

    # ---- writes ----

    async def retry_writes(self) -> None:
        now = self.now()
        due = await self._rows(
            "UPDATE tms_writes SET next_try_at=%s WHERE id IN (SELECT id FROM tms_writes w WHERE status IN"
            " ('pending','unknown','acknowledged') AND next_try_at <= %s AND NOT " + OVERTAKEN +
            " ORDER BY status='acknowledged', next_try_at LIMIT 5"  # unsent writes before read-backs
            " FOR UPDATE SKIP LOCKED) RETURNING id, tenant_id, case_id, created_at, action, status, body",
            (now + timedelta(seconds=120), now))
        for write in due:
            if self._stale(write):  # never send it: the desk checks what the TMS holds
                await self._rows("UPDATE tms_writes SET status='manual_review', updated_at=now() WHERE id=%s"
                                 " AND status IN ('pending','unknown') RETURNING id", (write["id"],))
                continue
            try:
                tms = await self.background(write["tenant_id"])
                await self.service.writer.run(tms, write["id"], time.monotonic() + JOB_SECONDS, read_back=True)
            except TmsError as error:  # an expired evaluator key, or an outage
                log.warning("write=%s not sent: %s", write["id"], type(error).__name__)
            if now - write["created_at"] >= GIVE_UP_AFTER:
                await self._rows("UPDATE tms_writes SET status='manual_review', updated_at=now() WHERE id=%s"
                                 " AND status IN ('pending','unknown','acknowledged') RETURNING id", (write["id"],))

    def _stale(self, write: dict) -> bool:
        """An unsent booking whose date or slot can no longer be asked for, say after the free host slept."""
        if write["action"] != "reattempt" or write["status"] == "acknowledged":
            return False
        day, slot = date.fromisoformat(write["body"]["date"]), write["body"]["slot"]
        return fit_date(day, slot, self.service.now()).reason != "ok"

    async def settle_cases(self) -> None:
        """Cases still executing although their write has finished, for example after a crash."""
        cases = await self._rows("SELECT id, last_customer_at FROM cases WHERE stage='executing' AND owner='agent'"
                                 " AND (busy_until IS NULL OR busy_until < %s)", (self.now(),))
        for row in cases:
            writes = await self._rows("SELECT action, body, status FROM tms_writes WHERE case_id=%s AND action <> 'opt_out'"
                                      " ORDER BY created_at DESC LIMIT 1", (row["id"],))
            write = writes[0] if writes else None
            if write and write["status"] in ("pending", "unknown"):
                continue
            if write is None and self.now() - row["last_customer_at"] < STUCK_AFTER:
                continue

            async def settle(case, write=write):
                if case["stage"] == "executing" and case["owner"] == "agent":
                    await self.service.settle(case, write)

            await self._with_lease(row["id"], settle)

    # ---- reminders ----

    def _quiet(self) -> bool:
        if not self.settings.quiet_hours:
            return False
        start, end = self.settings.quiet_hours
        hour = to_ist(self.now()).hour
        return start <= hour < end if start < end else hour >= start or hour < end

    async def timers(self) -> None:
        """One reminder, then the desk queue."""
        now = self.now()
        due = await self._rows("SELECT id, reminders_sent FROM cases WHERE stage IN ('awaiting_customer','awaiting_confirmation')"
                               " AND owner='agent' AND next_action_at <= %s ORDER BY next_action_at LIMIT 20", (now,))
        for row in due:
            if row["reminders_sent"] == 0 and self._quiet():
                continue

            async def act(case):
                if case["reminders_sent"]:
                    await store.hand_to_desk(self.pool, case, "no_reply")
                    return
                wait = timedelta(minutes=self.settings.handoff_minutes - self.settings.reminder_minutes)
                await store.remind(self.pool, case, await self._reminder(case), now + wait)

            await self._with_lease(row["id"], act)

    async def _reminder(self, case: dict) -> list[tuple[str, str]]:
        """The reminder, then the question still open."""
        messages = self.service.render(case, [Reply("reminder")])
        question = await self._rows("SELECT template, body FROM messages WHERE case_id=%s AND sender='agent'"
                                    " AND template <> 'reminder' ORDER BY id DESC LIMIT 1", (case["id"],))
        return messages + [(q["template"], q["body"]) for q in question]

    # ---- new NDRs ----

    async def sweep(self, seconds: float = JOB_SECONDS) -> int:
        """One page of the open NDRs. Only new ones reach the database. Returns how many were new."""
        if not self._scan_due():
            return 0
        if self.known is None:
            stored = await self._rows("SELECT ndr_id FROM ndrs WHERE tenant_id=%s", (self.tenant,))
            self.known = {row["ndr_id"] for row in stored}
        if self.page == 1 or self.pass_started is None:
            self.pass_started = self.now()
        tms = await self.background(self.tenant)
        ndrs, next_page = await tms.get_open_ndrs(self.page, time.monotonic() + seconds)
        new = [ndr for ndr in ndrs if ndr["ndr_id"] not in self.known]
        if new:
            async with self.pool.connection() as conn, conn.transaction():
                for ndr in new:
                    customer = ndr.get("customer") or {}
                    pii = {"name": customer.get("name"), "phone": customer.get("phone"),
                           "line1": (ndr.get("address") or {}).get("line1")}
                    await store.save_ndr(conn, self.tenant, ndr, self.service.crypto.phone_hash(customer.get("phone") or ""),
                                         self.service.crypto.encrypt(pii))
            self.known.update(ndr["ndr_id"] for ndr in new)
        self.page = next_page or 1
        if not next_page:
            self.swept_once, self.next_sweep = True, self.pass_started + SWEEP_PAUSE
        return len(new)

    async def contact(self) -> int:
        """Open cases for new NDRs, never more than MAX_OPEN_CASES held by the agent. Returns how many.
        Failures over a day old may hold at most BACKLOG_MAX_CASES of those places.

        Failures from the last 24 hours go before older ones. Within each, the brand holding the fewest cases goes first, so one brand cannot fill every place; within a brand,
        and between brands holding the same number, second attempts go first.

        Cases the desk owns do not count: silent customers must not stop new ones being contacted.

        Waits for one full sweep, so that "second attempts first" holds across all pages.
        """
        if not self.swept_once or self._quiet():
            return 0
        cutoff = self.now() - RECENT
        held = (await self._rows(
            "SELECT count(*) AS n, count(*) FILTER (WHERE m.attempted_at < %s) AS old FROM cases c"
            " JOIN ndrs m USING (tenant_id, ndr_id) WHERE c.tenant_id=%s AND c.stage <> 'closed' AND c.owner='agent'",
            (cutoff, self.tenant)))[0]
        room = min(self.settings.max_open_cases - held["n"], 5)
        if room <= 0:
            return 0
        brands = list(self.settings.pilot_brands)
        waiting = await self._rows(
            "WITH held AS (SELECT m.brand, count(*) AS n FROM cases c JOIN ndrs m USING (tenant_id, ndr_id)"
            "  WHERE c.tenant_id=%s AND c.stage <> 'closed' AND c.owner='agent' GROUP BY m.brand),"
            " waiting AS (SELECT n.*, attempted_at >= %s AS recent, row_number() OVER (PARTITION BY brand, attempted_at >= %s"
            "  ORDER BY attempt_no DESC NULLS LAST, attempted_at) AS place FROM ndrs n WHERE tenant_id=%s AND pii_enc IS NOT NULL AND (%s OR brand = ANY(%s))"
            "  AND NOT EXISTS (SELECT 1 FROM cases c WHERE c.tenant_id=n.tenant_id AND c.ndr_id=n.ndr_id)),"
            " ordered AS (SELECT waiting.*, row_number() OVER (PARTITION BY recent ORDER BY coalesce(held.n, 0) + place,"
            "  attempt_no DESC NULLS LAST, attempted_at) AS turn FROM waiting LEFT JOIN held USING (brand))"
            " SELECT * FROM ordered WHERE recent OR turn <= %s ORDER BY recent DESC, turn LIMIT %s",
            (self.tenant, cutoff, cutoff, self.tenant, not brands, brands,
             max(0, self.settings.backlog_max_cases - held["old"]), room))
        opened = 0
        for row in waiting:
            try:
                await self.service.contact(self.tenant, self._as_ndr(row))
                opened += 1
            except TmsKeyRefused:
                raise
            except TmsError as error:  # this one waits for the next round; the others do not
                log.warning("contact: TMS %s", type(error).__name__)
                self.missed = True
        return opened

    def _as_ndr(self, row: dict) -> dict:
        """A stored row in the shape the TMS sends."""
        pii = self.service.crypto.decrypt(row["pii_enc"])
        return {**{k: row[k] for k in ("ndr_id", "awb", "brand", "reason_code", "courier_remark", "attempt_no", "attempted_at")},
                "cod_amount": row["cod_amount"], "items": [{"name": row["item_name"]}],
                "customer": {"name": pii["name"], "phone": pii["phone"], "preferred_language": row["preferred_language"]},
                "address": {"line1": pii["line1"], "city": row["city"], "pincode": row["pincode"]}}

    # ---- retention ----

    async def purge(self) -> None:
        if self.next_purge and self.now() < self.next_purge:
            return
        times = {"now": self.now(), "old": self.now() - timedelta(days=KEPT_DAYS)}
        async with self.pool.connection() as conn, conn.transaction():
            for statement in PURGE:
                await conn.execute(statement, times)
        self.next_purge = self.now() + PURGE_EVERY
