"""Starting and counting calls. Only this file knows how a call reaches the customer.

Today there is one channel: the open chat page rings ("browser voice call"). A phone channel would be
another way to deliver a request made here; nothing else would need to change.
A call's history is the case's timeline, so no table is added.
"""
from app.cases import store

CALL_SECONDS = 180
CALLS_PER_DAY = 10  # in total, every case together
RING_SECONDS = 120

USED = "A voice call was already made or declined for this order. Please continue in the chat."
DAY_FULL = f"The limit of {CALLS_PER_DAY} browser voice calls a day is reached. Please use the chat."
NOT_NOW = "A voice call can start only while the agent is handling an open case."
BY_CHAT = "Address problems are handled by chat, so that no address is spoken to the voice service."

_CHAIN = ("(SELECT c.id FROM cases c JOIN cases this ON this.tenant_id=c.tenant_id AND this.ndr_id=c.ndr_id"
          " WHERE this.id=%s)")
_STATE = f"""SELECT
  coalesce(bool_or(type IN ('voice_answered','voice_declined')), false) AS used,
  coalesce(bool_or(type='voice_ringing' AND created_at > now() - interval '{RING_SECONDS} seconds'), false) AS ringing
  FROM events WHERE case_id IN {_CHAIN}"""
_TODAY = ("SELECT count(*) FROM events WHERE type='voice_answered' AND created_at >="
          " date_trunc('day', now() AT TIME ZONE 'Asia/Kolkata') AT TIME ZONE 'Asia/Kolkata'")


async def refusal(pool, case) -> str | None:
    """Why this case cannot be called now, or None."""
    if case["reason_code"] == "ADDRESS_ISSUE":
        return BY_CHAT
    if case["stage"] == "closed" or case["owner"] != "agent" or await store.is_opted_out(pool, case):
        return NOT_NOW
    async with pool.connection() as conn:
        used, _ = await (await conn.execute(_STATE, (case["id"],))).fetchone()
        (today,) = await (await conn.execute(_TODAY)).fetchone()
    if used:
        return USED
    return DAY_FULL if today >= CALLS_PER_DAY else None


async def ringing(pool, case) -> bool:
    async with pool.connection() as conn:
        used, rings = await (await conn.execute(_STATE, (case["id"],))).fetchone()
    return rings and not used and case["stage"] != "closed" and case["owner"] == "agent"


async def request(pool, case, actor: str) -> str | None:
    """Make the chat page ring. Returns why not, or None."""
    if why := await refusal(pool, case):
        return why
    async with pool.connection() as conn, conn.transaction():
        await store.record(conn, case["id"], "voice_ringing", actor=actor)
    return None


async def _once(pool, case, event: str, after: str) -> str | None:
    """Record `event` if the case is waiting for it, one caller at a time, so limits hold under a race."""
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("SELECT pg_advisory_xact_lock(hashtext('voice_call'))")
        seen = {row[0] for row in await (await conn.execute(
            f"SELECT type FROM events WHERE case_id IN {_CHAIN} AND type LIKE 'voice%%'", (case["id"],))).fetchall()}
        if after not in seen or seen & {event, "voice_declined"}:
            return USED
        if event == "voice_answered":
            (today,) = await (await conn.execute(_TODAY)).fetchone()
            if today >= CALLS_PER_DAY:
                return DAY_FULL
        await store.record(conn, case["id"], event, actor="customer")
    return None


async def answer(pool, case) -> str | None:
    return await refusal(pool, case) or await _once(pool, case, "voice_answered", "voice_ringing")


async def decline(pool, case) -> str | None:
    return await _once(pool, case, "voice_declined", "voice_ringing")


async def connect(pool, case) -> str | None:
    """One connection for each answered call."""
    return await _once(pool, case, "voice_connected", "voice_answered")
