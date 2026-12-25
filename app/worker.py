"""Work that happens outside a request: unsettled writes, reminders, new NDRs and purging (02, ADR-006).

One instance runs at a time, held by an advisory lock. Every "is it due?" compares against the clock
passed in, so tests move the clock instead of waiting. Stage changes still go through cases/store.py.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta

from psycopg.rows import dict_row

from app.agent.dates import to_ist
from app.agent.rules import Reply
from app.cases import store
from app.cases.service import Service
from app.config import Settings
from app.tms.client import TmsError

log = logging.getLogger("app.worker")

LOCK = 727_002
TICK_SECONDS = 5
SWEEP_PAUSE = timedelta(minutes=5)
PURGE_EVERY = timedelta(hours=1)
GIVE_UP_AFTER = timedelta(minutes=30)
STUCK_AFTER = timedelta(minutes=5)
JOB_SECONDS = 40  # time budget for one write or one page
KEPT_DAYS = 30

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

    async def run(self) -> None:
        """Until cancelled. A second instance waits for the lock and does nothing."""
        while True:
            try:
                async with self.pool.connection() as holder:
                    got = await (await holder.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,))).fetchone()
                    if got[0]:
                        try:
                            while True:
                                await self.tick()
                                await asyncio.sleep(TICK_SECONDS)
                                await holder.execute("SELECT 1")  # lost connection means lost lock: start again
                        finally:
                            if not holder.closed:
                                await holder.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("worker stopped; retrying")
            await asyncio.sleep(TICK_SECONDS)

    async def tick(self) -> None:
        """One round. A failing job is logged and does not stop the others."""
        for job in (self.retry_writes, self.settle_cases, self.timers, self.sweep, self.contact, self.purge):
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
            "UPDATE tms_writes SET next_try_at=%s WHERE id IN (SELECT id FROM tms_writes WHERE status IN"
            " ('pending','unknown','acknowledged') AND next_try_at <= %s ORDER BY next_try_at LIMIT 5"
            " FOR UPDATE SKIP LOCKED) RETURNING id, tenant_id, case_id, created_at",
            (now + timedelta(seconds=120), now))
        for write in due:
            try:
                tms = await self.background(write["tenant_id"])
                await self.service.writer.run(tms, write["id"], time.monotonic() + JOB_SECONDS)
            except TmsError as error:  # an expired evaluator key, or an outage
                log.warning("write=%s not sent: %s", write["id"], type(error).__name__)
            if now - write["created_at"] >= GIVE_UP_AFTER:
                await self._rows("UPDATE tms_writes SET status='manual_review', updated_at=now() WHERE id=%s"
                                 " AND status IN ('pending','unknown','acknowledged') RETURNING id", (write["id"],))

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

    async def sweep(self) -> None:
        """One page a round of the open NDRs; after the last page, a pause and start again."""
        if self.next_sweep and self.now() < self.next_sweep:
            return
        tms = await self.background(self.tenant)
        ndrs, next_page = await tms.get_open_ndrs(self.page, time.monotonic() + JOB_SECONDS)
        async with self.pool.connection() as conn, conn.transaction():
            for ndr in ndrs:
                customer = ndr.get("customer") or {}
                pii = {"name": customer.get("name"), "phone": customer.get("phone"),
                       "line1": (ndr.get("address") or {}).get("line1")}
                await store.save_ndr(conn, self.tenant, ndr, self.service.crypto.phone_hash(customer.get("phone") or ""),
                                     self.service.crypto.encrypt(pii))
        self.page = next_page or 1
        if not next_page:
            self.swept_once, self.next_sweep = True, self.now() + SWEEP_PAUSE

    async def contact(self) -> None:
        """Open cases for new NDRs, second attempts first, never more than MAX_OPEN_CASES at once.

        Waits for one full sweep, so that "second attempts first" holds across all pages.
        """
        if not self.swept_once or self._quiet():
            return
        open_cases = await self._rows("SELECT count(*) AS n FROM cases WHERE tenant_id=%s AND stage <> 'closed'", (self.tenant,))
        room = min(self.settings.max_open_cases - open_cases[0]["n"], 5)
        if room <= 0:
            return
        brands = list(self.settings.pilot_brands)
        waiting = await self._rows(
            "SELECT * FROM ndrs n WHERE tenant_id=%s AND pii_enc IS NOT NULL AND (%s OR brand = ANY(%s))"
            " AND NOT EXISTS (SELECT 1 FROM cases c WHERE c.tenant_id=n.tenant_id AND c.ndr_id=n.ndr_id)"
            " ORDER BY attempt_no DESC NULLS LAST, attempted_at LIMIT %s", (self.tenant, not brands, brands, room))
        for row in waiting:
            await self.service.contact(self.tenant, self._as_ndr(row))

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
