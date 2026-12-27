"""The write protocol (ARCHITECTURE.md): save, mark unknown, send the same bytes with the same key, read back.

With a worker running, the reply goes out as soon as the TMS accepts, and the worker reads back.

No database lock or transaction is held while waiting for the TMS.
"""
import asyncio
import hashlib
import json
import time
from dataclasses import dataclass

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import logs
from app.tms.client import TmsClient, TmsError, backoff
from app.tms.verify import returned, shows

SENDING = ("pending", "unknown")
READ_BACK_WAITS = (0, 5, 30)
GUARDED = ("reattempt", "address", "prepaid")  # never sent for a returned shipment
RETURNED = "RETURNED"  # our own error code: nothing was refused by the TMS
RELEASED = "RELEASED"  # an operator saw it was absent and let it go: it is never sent again


class ReturnHeld(Exception):
    """A return is accepted, unanswered or under review: the shipment takes no other change."""


class Unsettled(Exception):
    """A change is still on its way, so a return cannot be saved beside it."""


async def return_held(conn, tenant_id: str, awb: str) -> bool:
    return await (await conn.execute("SELECT 1 FROM tms_writes WHERE tenant_id=%s AND awb=%s AND action='rto'"
                                     " AND status <> 'rejected'", (tenant_id, awb))).fetchone() is not None


async def _one_at_a_time(conn, tenant_id: str, awb: str, action: str) -> None:
    """Held until the transaction ends, so a return and a change cannot both pass the check."""
    if action not in (*GUARDED, "rto"):
        return
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"{tenant_id}:{awb}",))
    if action != "rto":
        if await return_held(conn, tenant_id, awb):
            raise ReturnHeld()
    elif await (await conn.execute("SELECT 1 FROM tms_writes WHERE tenant_id=%s AND awb=%s AND action = ANY(%s)"
                                   " AND status IN ('pending','unknown')", (tenant_id, awb, list(GUARDED)))).fetchone():
        raise Unsettled()


@dataclass(frozen=True)
class Result:
    status: str
    error: str = ""  # the TMS error code when rejected


def encode(body: dict) -> bytes:
    """The same body always becomes the same bytes."""
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def idempotency_key(tenant_id: str, ndr_id: str, action: str, body: dict, decision_no: int) -> str:
    parts = [tenant_id, ndr_id, action, encode(body).decode(), str(decision_no)]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


async def add_event(conn, case_id, type_: str, detail: dict, actor: str = "system") -> None:
    await conn.execute("INSERT INTO events(case_id, type, actor, detail) VALUES (%s, %s, %s, %s)",
                       (case_id, type_, actor, Jsonb(detail)))


async def create(conn, *, tenant_id, case_id, ndr_id, awb, action, body, decision_no, confirmed_by="customer"):
    """Save a write before anything is sent. Call inside the caller's transaction.

    Returns the id of the live booking instead if it already holds exactly this date and slot.
    A UniqueViolation means another booking for this NDR is still unsettled.
    """
    await _one_at_a_time(conn, tenant_id, awb, action)
    if action == "address":
        logs.hold(body.get("line1"), body.get("landmark"))
    if action == "reattempt":
        live = await (await conn.execute(
            "SELECT id, body, status FROM tms_writes WHERE tenant_id=%s AND ndr_id=%s AND action='reattempt'"
            " AND status <> 'rejected' AND replaced_at IS NULL FOR UPDATE", (tenant_id, ndr_id))).fetchone()
        if live and live[1] == body:
            return live[0]
        if live and live[2] in ("acknowledged", "verified"):  # the customer changed the booking
            await conn.execute("UPDATE tms_writes SET replaced_at=now() WHERE id=%s", (live[0],))
    row = await (await conn.execute(
        "INSERT INTO tms_writes(tenant_id, case_id, ndr_id, awb, action, decision_no, body, idempotency_key,"
        " confirmed_by, next_try_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s, now() + interval '120 seconds') RETURNING id",
        (tenant_id, case_id, ndr_id, awb, action, decision_no, Jsonb(body),
         idempotency_key(tenant_id, ndr_id, action, body, decision_no), confirmed_by))).fetchone()
    await add_event(conn, case_id, "write_requested", {"write_id": str(row[0]), "action": action})
    return row[0]


class Writer:
    def __init__(self, pool, keys_dedupe=True, sleep=asyncio.sleep, clock=time.monotonic, defer_read_back=False):
        self.pool, self.keys_dedupe = pool, keys_dedupe
        self.defer_read_back = defer_read_back  # only with a worker: a read-back is never skipped
        self.sleep, self.clock = sleep, clock

    async def run(self, tms: TmsClient, write_id, deadline: float, read_back=False) -> Result:
        """Settle the write if it can be done before the deadline; otherwise leave it for the worker."""
        write = await self._load(write_id)
        attempt = 0
        while write["status"] in SENDING:
            if write["status"] == "unknown" and write["action"] == "reattempt" and not self.keys_dedupe:
                return await self._settle_by_reading(tms, write, deadline)  # never resend: it could book twice
            if write["action"] in GUARDED:
                gone = await self._returned(tms, write, deadline)
                if gone is None:
                    break  # the shipment could not be read: nothing is sent blind
                if gone:
                    await self._block(write)
                    write = await self._load(write_id)
                    break
            wait = await self._send_once(tms, write, deadline)
            write = await self._load(write_id)
            if wait is None:
                break
            wait = wait or backoff(attempt)
            attempt += 1
            if self.clock() + wait >= deadline:
                break
            await self.sleep(wait)
        if write["status"] == "acknowledged" and (read_back or not self.defer_read_back):
            await self._read_back(tms, write, deadline)
        write = await self._load(write_id)
        if write["status"] in ("pending", "unknown", "acknowledged"):
            await self._release(write_id)
        error = write["last_error"] or ""
        return Result(write["status"], error if write["status"] == "rejected" or error == RETURNED else "")

    async def _returned(self, tms, write, deadline) -> bool | None:
        """From our own records, then a fresh read. None if the TMS did not answer."""
        async with self.pool.connection() as conn:
            if await return_held(conn, write["tenant_id"], write["awb"]):
                return True
        try:
            shipment = await tms.get_shipment(write["awb"], deadline)
        except TmsError:
            return None
        return returned(shipment)

    async def _block(self, write) -> None:
        """Never sent is refused outright; one that may have been sent is for the desk to check."""
        status = "rejected" if write["status"] == "pending" else "manual_review"
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute("UPDATE tms_writes SET status=%s, last_error=%s, updated_at=now() WHERE id=%s",
                               (status, RETURNED, write["id"]))
            await add_event(conn, write["case_id"], "write_blocked", {"write_id": str(write["id"]),
                                                                     "action": write["action"], "why": "returned"})

    async def _send_once(self, tms, write, deadline) -> float | None:
        """Returns None when there is nothing to retry, else the seconds to wait (0: use backoff)."""
        before = write["status"]
        if not await self._set(write, "unknown", "write_attempted", attempted=True):  # committed BEFORE sending
            return None
        answer = await tms.post_action(write["awb"], write["action"], encode(write["body"]),
                                       write["idempotency_key"], deadline)
        if answer.ok:
            await self._set(write, "acknowledged", "write_acknowledged", answer)
        elif answer.status == 429:
            await self._set(write, before, None, answer)  # refused before being processed
            return answer.retry_after
        elif answer.retryable:
            await self._set(write, "unknown", "write_unknown", answer)
            return 0
        elif before == "unknown":  # an earlier try may have worked, so this refusal proves nothing
            found = await self._shown(tms, write, deadline)
            await self._set(write, "verified" if found else "manual_review",
                            "write_verified" if found else "write_review", answer)
        else:
            await self._set(write, "rejected", "write_rejected", answer)
        return None

    async def _shown(self, tms, write, deadline, can_wait=False) -> bool | None:
        """True or False from the shipment read; None if it could not be read."""
        try:
            shipment = await tms.get_shipment(write["awb"], deadline, can_wait=can_wait)
        except TmsError:
            return None
        return shipment is not None and shows(write["action"], write["body"], shipment)

    async def _read_back(self, tms, write, deadline) -> None:
        for wait in READ_BACK_WAITS:
            if self.clock() + wait >= deadline and wait:
                return  # stays acknowledged; the worker reads again
            await self.sleep(wait)
            found = await self._shown(tms, write, deadline, can_wait=True)
            if found is None:
                return
            if found:
                await self._set(write, "verified", "write_verified")
                return
        await self._set(write, "manual_review", "write_review")

    async def _settle_by_reading(self, tms, write, deadline) -> Result:
        for wait in (0, 1, 2):
            await self.sleep(wait)
            found = await self._shown(tms, write, deadline)
            if found is None:
                await self._release(write["id"])
                return Result("unknown")
            if found:
                await self._set(write, "verified", "write_verified")
                return Result("verified")
        await self._set(write, "manual_review", "write_review")
        return Result("manual_review")

    async def _load(self, write_id) -> dict:
        async with self.pool.connection() as conn:
            cursor = conn.cursor(row_factory=dict_row)
            return await (await cursor.execute("SELECT * FROM tms_writes WHERE id=%s", (write_id,))).fetchone()

    async def _set(self, write, status, event, answer=None, attempted=False) -> bool:
        """False, changing nothing, once an operator has released the write."""
        http_status = answer.status if answer else None
        error = (answer.code or "no answer") if answer and not answer.ok else None
        async with self.pool.connection() as conn, conn.transaction():
            changed = await conn.execute(
                "UPDATE tms_writes SET status=%s, attempts=attempts+%s, last_http_status=coalesce(%s, last_http_status),"
                " last_error=coalesce(%s, last_error), updated_at=now() WHERE id=%s AND last_error IS DISTINCT FROM %s",
                (status, int(attempted), http_status, error, write["id"], RELEASED))
            if not changed.rowcount:
                return False
            if event:
                detail = {"write_id": str(write["id"]), "action": write["action"], "http_status": http_status}
                await add_event(conn, write["case_id"], event, detail)
        return True

    async def _release(self, write_id) -> None:
        async with self.pool.connection() as conn:
            await conn.execute("UPDATE tms_writes SET next_try_at=now() WHERE id=%s", (write_id,))
