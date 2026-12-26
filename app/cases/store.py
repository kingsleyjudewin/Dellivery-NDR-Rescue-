"""All SQL for cases and their conversation, and the only code that changes stage, owner or outcome.

Nothing here calls the network, so no lock is ever held during a TMS or LLM call.
"""
import asyncio
import time
import uuid

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.tms import writer
from app.tms.writer import create as create_write

LEASE_SECONDS = 90
REMINDER_MINUTES = 45
TRANSITIONS = {
    "new": {"awaiting_customer", "awaiting_confirmation", "closed"},
    "awaiting_customer": {"awaiting_customer", "awaiting_confirmation", "closed"},
    "awaiting_confirmation": {"executing", "awaiting_customer", "awaiting_confirmation", "closed"},
    "executing": {"closed", "awaiting_customer"},
    "closed": set(),
}

CASE = ("SELECT c.*, n.brand, n.reason_code, n.city, n.pincode AS record_pincode, n.item_name, n.cod_amount, n.pii_enc, n.phone_hash"
        " FROM cases c JOIN ndrs n USING (tenant_id, ndr_id)")


class IllegalTransition(Exception):
    pass


async def _one(conn, sql, args=()):
    return await (await conn.cursor(row_factory=dict_row).execute(sql, args)).fetchone()


async def _all(conn, sql, args=()):
    return await (await conn.cursor(row_factory=dict_row).execute(sql, args)).fetchall()


async def record(conn, case_id, type_: str, detail: dict | None = None, actor: str = "system") -> None:
    """Add to the timeline. Never put a phone number, address or key in detail."""
    await conn.execute("INSERT INTO events(case_id, type, actor, detail) VALUES (%s,%s,%s,%s)",
                       (case_id, type_, actor, Jsonb(detail or {})))


# ---- reading ----

async def newest(pool, case_id) -> dict | None:
    """The last case in the chain that starts at case_id, with its NDR. None if unknown."""
    try:
        case_id = uuid.UUID(str(case_id))
    except ValueError:
        return None
    async with pool.connection() as conn:
        return await _one(conn, """
            WITH RECURSIVE chain AS (
              SELECT id, 0 AS depth FROM cases WHERE id = %s
              UNION ALL SELECT c.id, chain.depth + 1 FROM cases c JOIN chain ON c.previous_case_id = chain.id)
            """ + CASE + " JOIN chain ON chain.id = c.id ORDER BY chain.depth DESC LIMIT 1", (case_id,))


async def first_in_chain(pool, case_id):
    async with pool.connection() as conn:
        row = await _one(conn, """
            WITH RECURSIVE chain AS (
              SELECT id, previous_case_id FROM cases WHERE id = %s
              UNION ALL SELECT c.id, c.previous_case_id FROM cases c JOIN chain ON c.id = chain.previous_case_id)
            SELECT id FROM chain WHERE previous_case_id IS NULL""", (case_id,))
    return row["id"]


async def last_question(pool, case_id) -> str | None:
    async with pool.connection() as conn:
        row = await _one(conn, "SELECT template FROM messages WHERE case_id=%s AND sender='agent'"
                               " AND template <> 'reminder' ORDER BY id DESC LIMIT 1", (case_id,))
    return row["template"] if row else None


async def stop_asked(pool, case) -> bool:
    async with pool.connection() as conn:
        return await _one(conn, "SELECT 1 AS x FROM messages m JOIN cases c ON c.id = m.case_id"
                                " WHERE c.tenant_id=%s AND c.ndr_id=%s AND m.template='ask_stop'",
                          (case["tenant_id"], case["ndr_id"])) is not None


async def address_confirmed(pool, case) -> bool:
    async with pool.connection() as conn:
        return await _one(conn, "SELECT 1 AS x FROM tms_writes WHERE tenant_id=%s AND ndr_id=%s AND action='address'"
                                " AND status IN ('acknowledged','verified')", (case["tenant_id"], case["ndr_id"])) is not None


async def confirmed(pool, case) -> dict:
    """The newest accepted body of each kind of change for this shipment."""
    async with pool.connection() as conn:
        rows = await _all(conn, "SELECT action, body FROM tms_writes WHERE tenant_id=%s AND awb=%s AND action <> 'opt_out'"
                                " AND status IN ('acknowledged','verified') AND replaced_at IS NULL AND body <> '{}'"
                                " ORDER BY created_at", (case["tenant_id"], case["awb"]))
    return {r["action"]: r["body"] for r in rows}


async def outcome_repeated(pool, case) -> bool:
    """Has a "thanks" already been answered with the outcome since the case closed?

    An answer to a question does not count: the thanks that follows it still gets its one reply.
    """
    async with pool.connection() as conn:
        return await _one(conn, "SELECT 1 AS x FROM messages a JOIN messages q ON q.id = a.reply_to"
                                " WHERE a.case_id=%s AND a.sender='agent' AND a.created_at > %s"
                                " AND (a.template LIKE 'done\\_%%' OR a.template='desk_contact')"
                                " AND q.understanding->>'intent' = 'acknowledge'",
                          (case["id"], case["closed_at"])) is not None


async def suppression(conn, tenant_id: str, awb: str, phone_hash: str) -> tuple[str, str, str]:
    """What a STOP silences: (key stored in opt_outs, ndrs column, its value).

    A desk tenant blocks the phone number: it identifies the customer. An eval tenant blocks only the AWB,
    because every test NDR the sandbox creates carries the same number, so there it identifies nobody.
    """
    tenant = await _one(conn, "SELECT label FROM tenants WHERE id=%s", (tenant_id,))
    if tenant["label"] == "eval":
        return f"awb:{awb}", "awb", awb
    return phone_hash, "phone_hash", phone_hash


async def opted_out(conn, tenant_id: str, awb: str, phone_hash: str) -> bool:
    key, _, _ = await suppression(conn, tenant_id, awb, phone_hash)
    return await _one(conn, "SELECT 1 AS x FROM opt_outs WHERE tenant_id=%s AND phone_hash=%s",
                      (tenant_id, key)) is not None


async def is_opted_out(pool, case) -> bool:
    async with pool.connection() as conn:
        return await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"])


async def return_held(pool, tenant_id: str, awb: str) -> bool:
    async with pool.connection() as conn:
        return await writer.return_held(conn, tenant_id, awb)


# ---- the customer's message ----

async def save_customer_message(pool, case, text: str, client_id: str | None) -> int:
    """Returns the message id. A client_id already used for this NDR returns the first one's id."""
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("SELECT 1 FROM ndrs WHERE tenant_id=%s AND ndr_id=%s FOR UPDATE",
                           (case["tenant_id"], case["ndr_id"]))
        if client_id:
            seen = await _one(conn, "SELECT m.id FROM messages m JOIN cases c ON c.id=m.case_id WHERE c.tenant_id=%s"
                                    " AND c.ndr_id=%s AND m.client_id=%s", (case["tenant_id"], case["ndr_id"], client_id))
            if seen:
                return seen["id"]
        row = await _one(conn, "INSERT INTO messages(case_id, sender, body, client_id) VALUES (%s,'customer',%s,%s)"
                               " RETURNING id", (case["id"], text, client_id))
        await conn.execute("UPDATE cases SET last_customer_at=now() WHERE id=%s", (case["id"],))
        await record(conn, case["id"], "customer_replied", actor="customer")
    return row["id"]


async def answered(pool, message_id: int) -> list[str] | None:
    """The replies to a message already handled, or None if it has not been."""
    async with pool.connection() as conn:
        done = await _one(conn, "SELECT understanding FROM messages WHERE id=%s", (message_id,))
        rows = await _all(conn, "SELECT body FROM messages WHERE reply_to=%s ORDER BY id", (message_id,))
    return [r["body"] for r in rows] if rows or done["understanding"] is not None else None


async def save_understanding(pool, case_id, message_id: int, understanding: dict) -> None:
    async with pool.connection() as conn, conn.transaction():
        await conn.execute("UPDATE messages SET understanding=%s WHERE id=%s", (Jsonb(understanding), message_id))
        await record(conn, case_id, "understood", {k: understanding[k] for k in ("intent", "day", "slot", "language", "path")})


async def set_language(pool, case_id, language: str) -> None:
    async with pool.connection() as conn:
        await conn.execute("UPDATE cases SET language=%s WHERE id=%s", (language, case_id))


async def note(pool, case_id, type_: str, detail: dict) -> None:
    async with pool.connection() as conn:
        await record(conn, case_id, type_, detail)


# ---- the processing lease: one message at a time per conversation ----

async def lease(pool, case_id, deadline: float) -> uuid.UUID | None:
    token = uuid.uuid4()
    while True:
        async with pool.connection() as conn:
            row = await _one(conn, "UPDATE cases SET busy_token=%s, busy_until=now() + make_interval(secs => %s)"
                                   " WHERE id=%s AND (busy_until IS NULL OR busy_until < now()) RETURNING id",
                             (token, LEASE_SECONDS, case_id))
        if row:
            return token
        if time.monotonic() >= deadline:
            return None
        await asyncio.sleep(0.05)


async def release(pool, case_id, token) -> None:
    async with pool.connection() as conn:
        await conn.execute("UPDATE cases SET busy_token=NULL, busy_until=NULL WHERE id=%s AND busy_token=%s",
                           (case_id, token))


# ---- changing a case ----

async def advance(conn, case_id, from_stage: str, to_stage: str, version: int, outcome: str | None = None) -> bool:
    """The only change of stage. False if the case moved on in the meantime."""
    if to_stage not in TRANSITIONS[from_stage]:
        raise IllegalTransition(f"{from_stage} -> {to_stage}")
    closing = to_stage == "closed"
    result = await conn.execute(
        "UPDATE cases SET stage=%s, outcome=%s, version=version+1,"
        " closed_at = CASE WHEN %s THEN now() END,"
        " next_action_at = CASE WHEN %s IN ('awaiting_customer','awaiting_confirmation')"
        "                       THEN now() + make_interval(mins => %s) END,"
        # A closed case keeps the date and slot it agreed, never the address.
        " draft = CASE WHEN %s THEN draft - 'line1' - 'landmark' - 'pincode' - 'city' ELSE draft END"
        " WHERE id=%s AND stage=%s AND version=%s",
        (to_stage, outcome, closing, to_stage, REMINDER_MINUTES, closing, case_id, from_stage, version))
    return result.rowcount == 1


async def add_messages(conn, case_id, messages: list[tuple[str, str]], reply_to: int | None = None) -> None:
    for template, body in messages:
        await conn.execute("INSERT INTO messages(case_id, sender, body, template, reply_to) VALUES (%s,'agent',%s,%s,%s)",
                           (case_id, body, template, reply_to))


async def send_guarded(pool, case, message_id, messages, *, stage, outcome=None, draft=None, unclear_count=0,
                       handoff: str | None = None) -> bool:
    """Save the replies and the new state together, only if nobody else has taken the case since we read it."""
    async with pool.connection() as conn, conn.transaction():
        now = await _one(conn, "SELECT stage, owner, version FROM cases WHERE id=%s FOR UPDATE", (case["id"],))
        if now["version"] != case["version"] or now["owner"] != "agent" \
                or await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"]):
            await record(conn, case["id"], "reply_dropped")
            return False
        await add_messages(conn, case["id"], messages, message_id)
        await conn.execute("UPDATE cases SET draft=%s, unclear_count=%s WHERE id=%s",
                           (Jsonb(case["draft"] if draft is None else draft), unclear_count, case["id"]))
        if now["stage"] != "closed" and (stage != now["stage"] or stage.startswith("awaiting")):
            assert await advance(conn, case["id"], now["stage"], stage, now["version"], outcome)
            if stage == "closed":
                await record(conn, case["id"], "closed", {"outcome": outcome})
        if handoff:
            await _hand_off(conn, case["id"], handoff)
    return True


async def _hand_off(conn, case_id, reason: str) -> None:
    await conn.execute("UPDATE cases SET owner='human', handoff_reason=%s, version=version+1 WHERE id=%s",
                       (reason, case_id))
    await record(conn, case_id, "handed_to_desk", {"reason": reason})


async def begin_write(pool, case, *, action: str, body: dict, draft: dict):
    """Customer said yes: save the write and move to executing, in one transaction.

    Returns (write_id, the case's new version), or None if the case was taken over or opted out.
    """
    async with pool.connection() as conn, conn.transaction():
        now = await _one(conn, "SELECT stage, owner, version, decision_no FROM cases WHERE id=%s FOR UPDATE", (case["id"],))
        if now["version"] != case["version"] or now["owner"] != "agent" \
                or await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"]):
            await record(conn, case["id"], "reply_dropped")
            return None
        number = now["decision_no"] + 1
        await conn.execute("UPDATE cases SET decision_no=%s, draft=%s, unclear_count=0 WHERE id=%s",
                           (number, Jsonb(draft), case["id"]))
        await record(conn, case["id"], "confirmed", {"action": action}, actor="customer")
        assert await advance(conn, case["id"], now["stage"], "executing", now["version"])
        write_id = await create_write(conn, tenant_id=case["tenant_id"], case_id=case["id"], ndr_id=case["ndr_id"],
                                      awb=case["awb"], action=action, body=body, decision_no=number)
    return write_id, now["version"] + 1


async def opt_out(pool, case, message_id: int, confirmation: str):
    """STOP, in one local transaction (06). Returns the outbox write id, or None if already opted out."""
    async with pool.connection() as conn, conn.transaction():
        key, column, value = await suppression(conn, case["tenant_id"], case["awb"], case["phone_hash"])
        first = await _one(conn, "INSERT INTO opt_outs(tenant_id, phone_hash) VALUES (%s,%s) ON CONFLICT DO NOTHING"
                                 " RETURNING 1 AS x", (case["tenant_id"], key))
        if not first:
            return None
        open_cases = await _all(conn, "SELECT c.id, c.stage, c.version FROM cases c JOIN ndrs n USING (tenant_id, ndr_id)"
                                      f" WHERE c.tenant_id=%s AND n.{column}=%s AND c.stage <> 'closed' FOR UPDATE OF c",
                                (case["tenant_id"], value))
        for other in open_cases:
            assert await advance(conn, other["id"], other["stage"], "closed", other["version"], "opted_out")
            await record(conn, other["id"], "opted_out", actor="customer")
            await record(conn, other["id"], "closed", {"outcome": "opted_out"})
        await add_messages(conn, case["id"], [("done_opt_out", confirmation)], message_id)
        number = (await _one(conn, "UPDATE cases SET decision_no=decision_no+1 WHERE id=%s RETURNING decision_no",
                             (case["id"],)))["decision_no"]
        return await create_write(conn, tenant_id=case["tenant_id"], case_id=case["id"], ndr_id=case["ndr_id"],
                                  awb=case["awb"], action="opt_out", body={}, decision_no=number)


async def create_linked(conn, previous: dict, *, stage="new", owner="agent", handoff: str | None = None):
    row = await _one(conn, "INSERT INTO cases(tenant_id, ndr_id, awb, previous_case_id, language, reminders_sent,"
                           " decision_no, stage, owner, handoff_reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                     (previous["tenant_id"], previous["ndr_id"], previous["awb"], previous["id"], previous["language"],
                      previous["reminders_sent"], previous["decision_no"], stage, owner, handoff))
    await record(conn, row["id"], "case_linked", {"previous": str(previous["id"])})
    return row["id"]


async def open_linked(pool, previous: dict) -> dict:
    """A later request after a closed case gets its own case."""
    async with pool.connection() as conn, conn.transaction():
        case_id = await create_linked(conn, previous)
    return await newest(pool, case_id)


async def linked_to_desk(pool, previous: dict, message_id: int, messages, reason: str) -> None:
    """After a closed case: a case in the desk queue, and the customer is told once."""
    async with pool.connection() as conn, conn.transaction():
        if await opted_out(conn, previous["tenant_id"], previous["awb"], previous["phone_hash"]):
            return
        case_id = await create_linked(conn, previous, stage="awaiting_customer", owner="human", handoff=reason)
        await record(conn, case_id, "handed_to_desk", {"reason": reason})
        await add_messages(conn, case_id, messages, message_id)


# ---- starting a conversation ----

async def save_ndr(conn, tenant_id: str, ndr: dict, phone_hash: str, pii_enc: bytes) -> None:
    await conn.execute(
        "INSERT INTO ndrs(tenant_id, ndr_id, awb, brand, reason_code, courier_remark, attempt_no, attempted_at,"
        " cod_amount, item_name, preferred_language, city, pincode, pii_enc, phone_hash)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (tenant_id, ndr_id) DO NOTHING",
        (tenant_id, ndr["ndr_id"], ndr["awb"], ndr.get("brand", ""), ndr["reason_code"], ndr.get("courier_remark"),
         ndr.get("attempt_no"), ndr["attempted_at"], ndr.get("cod_amount"),
         ", ".join(item.get("name", "") for item in ndr.get("items") or []),
         (ndr.get("customer") or {}).get("preferred_language"), (ndr.get("address") or {}).get("city"),
         (ndr.get("address") or {}).get("pincode"), pii_enc, phone_hash))


async def start(pool, tenant_id: str, ndr: dict, *, phone_hash: str, pii_enc: bytes, language: str,
                opening: list[tuple[str, str]], handoff: str | None) -> tuple[uuid.UUID, list[str]]:
    """04, POST /api/eval/conversations, steps 3 to 6, in one transaction."""
    async with pool.connection() as conn, conn.transaction():
        await save_ndr(conn, tenant_id, ndr, phone_hash, pii_enc)
        await conn.execute("SELECT 1 FROM ndrs WHERE tenant_id=%s AND ndr_id=%s FOR UPDATE", (tenant_id, ndr["ndr_id"]))
        last = await _one(conn, """SELECT * FROM cases c WHERE tenant_id=%s AND ndr_id=%s AND NOT EXISTS
                                   (SELECT 1 FROM cases n WHERE n.previous_case_id = c.id)""", (tenant_id, ndr["ndr_id"]))
        stopped = await opted_out(conn, tenant_id, ndr["awb"], phone_hash)
        returning = handoff == "returned"
        if last and returning and last["handoff_reason"] == "returned":  # already told
            rows = await _all(conn, "SELECT body FROM messages WHERE case_id=%s AND sender='agent' ORDER BY id", (last["id"],))
            return last["id"], [r["body"] for r in rows]
        if last and last["stage"] != "closed":
            replied = await _one(conn, "SELECT 1 AS x FROM messages WHERE case_id=%s AND sender='customer'", (last["id"],))
            if not replied and not stopped and not returning:
                rows = await _all(conn, "SELECT body FROM messages WHERE case_id=%s AND sender='agent' ORDER BY id", (last["id"],))
                return last["id"], [r["body"] for r in rows]
            assert await advance(conn, last["id"], last["stage"], "closed", last["version"],
                                 "opted_out" if stopped else "superseded")
            await record(conn, last["id"], "closed", {"outcome": "opted_out" if stopped else "superseded"})
        if stopped and last and last["outcome"] == "opted_out":
            return last["id"], []
        previous = (last["id"], last["decision_no"], last["reminders_sent"]) if last else (None, 0, 0)
        row = await _one(conn, "INSERT INTO cases(tenant_id, ndr_id, awb, previous_case_id, decision_no, reminders_sent,"
                               " language) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                         (tenant_id, ndr["ndr_id"], ndr["awb"], *previous, language))
        case_id = row["id"]
        await record(conn, case_id, "ndr_received", {"reason_code": ndr["reason_code"]})
        if stopped:
            assert await advance(conn, case_id, "new", "closed", 0, "opted_out")
            return case_id, []
        await add_messages(conn, case_id, opening)
        assert await advance(conn, case_id, "new", "awaiting_customer", 0)
        await conn.execute("UPDATE cases SET contacted_at=now() WHERE id=%s", (case_id,))
        await record(conn, case_id, "contacted")
        if handoff:
            await _hand_off(conn, case_id, handoff)
    return case_id, [body for _, body in opening]


# ---- tenants: one per TMS key ----

KEY_DAYS = 7  # an evaluator's key is kept this long after its last use


async def save_tenant_key(pool, tenant_id: str, key_enc: bytes) -> None:
    async with pool.connection() as conn:
        await conn.execute("INSERT INTO tenants(id, label, tms_key_enc, key_expires_at) VALUES (%s,'eval',%s,"
                           " now() + make_interval(days => %s)) ON CONFLICT (id) DO UPDATE"
                           " SET tms_key_enc=EXCLUDED.tms_key_enc, key_expires_at=EXCLUDED.key_expires_at",
                           (tenant_id, key_enc, KEY_DAYS))


async def use_tenant_key(pool, tenant_id: str) -> bytes | None:
    """The encrypted key, pushing its expiry forward. None once it has expired."""
    async with pool.connection() as conn:
        row = await _one(conn, "UPDATE tenants SET key_expires_at=now() + make_interval(days => %s)"
                               " WHERE id=%s AND key_expires_at > now() RETURNING tms_key_enc", (KEY_DAYS, tenant_id))
    return bytes(row["tms_key_enc"]) if row and row["tms_key_enc"] else None


async def drop_unused_tenant(pool, tenant_id: str) -> None:
    """The TMS refused the key: keep nothing about it."""
    async with pool.connection() as conn:
        await conn.execute("DELETE FROM tenants t WHERE id=%s AND NOT EXISTS"
                           " (SELECT 1 FROM ndrs n WHERE n.tenant_id=t.id)", (tenant_id,))


# ---- timers (the worker) ----

async def desk_tenant(pool, tenant_id: str) -> None:
    """The desk's own key lives in the environment, so nothing is stored for it."""
    async with pool.connection() as conn:
        await conn.execute("INSERT INTO tenants(id, label) VALUES (%s,'desk') ON CONFLICT (id) DO UPDATE SET label='desk'",
                           (tenant_id,))


async def remind(pool, case: dict, messages: list[tuple[str, str]], next_at) -> bool:
    """The one reminder. False if the case changed since it was read."""
    async with pool.connection() as conn, conn.transaction():
        if await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"]):
            return False
        result = await conn.execute(
            "UPDATE cases SET reminders_sent=1, next_action_at=%s, version=version+1 WHERE id=%s AND version=%s"
            " AND owner='agent' AND reminders_sent=0", (next_at, case["id"], case["version"]))
        if not result.rowcount:
            return False
        await add_messages(conn, case["id"], messages)
        await record(conn, case["id"], "reminder_sent")
    return True


async def hand_to_desk(pool, case: dict, reason: str) -> bool:
    """For timers: no message to the customer."""
    async with pool.connection() as conn, conn.transaction():
        row = await _one(conn, "SELECT id FROM cases WHERE id=%s AND version=%s AND owner='agent' AND stage <> 'closed'"
                               " FOR UPDATE", (case["id"], case["version"]))
        if not row:
            return False
        await _hand_off(conn, case["id"], reason)
    return True


async def return_to_agent(pool, case: dict) -> bool:
    """A customer who was only silent has written: the agent takes the case back, unless someone holds it."""
    async with pool.connection() as conn, conn.transaction():
        result = await conn.execute(
            "UPDATE cases SET owner='agent', handoff_reason=NULL, version=version+1,"
            " next_action_at=now() + make_interval(mins => %s) WHERE id=%s AND owner='human' AND operator IS NULL"
            " AND handoff_reason='no_reply' AND stage <> 'closed'", (REMINDER_MINUTES, case["id"]))
        if result.rowcount:
            await record(conn, case["id"], "returned_to_agent", {"why": "customer replied"})
    return result.rowcount == 1


async def tell_once(pool, case: dict, message_id: int, messages) -> bool:
    """Send only if this case has not already told the customer that the team or the return will follow."""
    async with pool.connection() as conn, conn.transaction():
        row = await _one(conn, "SELECT operator FROM cases WHERE id=%s FOR UPDATE", (case["id"],))
        if row["operator"] is not None or await _one(
                conn, "SELECT 1 AS x FROM messages WHERE case_id=%s AND template IN ('to_desk','being_returned')",
                (case["id"],)):
            return False
        await add_messages(conn, case["id"], messages, message_id)
    return True


# ---- the desk ----

async def take_over(pool, case_id, operator: str) -> bool:
    async with pool.connection() as conn, conn.transaction():
        row = await _one(conn, "UPDATE cases SET owner='human', operator=%s, version=version+1 WHERE id=%s"
                               " AND stage <> 'closed' AND operator IS NULL RETURNING id", (operator, case_id))
        if row:
            await record(conn, case_id, "taken_over", actor=f"operator:{operator}")
    return row is not None


async def hand_back(pool, case_id, operator: str) -> bool:
    async with pool.connection() as conn, conn.transaction():
        now = await _one(conn, "SELECT stage, version, operator FROM cases WHERE id=%s FOR UPDATE", (case_id,))
        if not now or now["operator"] != operator or now["stage"] == "closed":
            return False
        if now["stage"] != "awaiting_customer":
            assert await advance(conn, case_id, now["stage"], "awaiting_customer", now["version"])
        await conn.execute("UPDATE cases SET owner='agent', operator=NULL, handoff_reason=NULL, version=version+1,"
                           " next_action_at=now() + make_interval(mins => %s) WHERE id=%s", (REMINDER_MINUTES, case_id))
        await record(conn, case_id, "handed_back", actor=f"operator:{operator}")
    return True


async def operator_message(pool, case_id, operator: str, text: str) -> dict | None:
    """Saved only if this operator owns the case and the customer has not opted out."""
    async with pool.connection() as conn, conn.transaction():
        case = await _one(conn, CASE + " WHERE c.id=%s FOR UPDATE OF c", (case_id,))
        if case["operator"] != operator or await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"]):
            return None
        row = await _one(conn, "INSERT INTO messages(case_id, sender, body) VALUES (%s,'operator',%s)"
                               " RETURNING sender, body, created_at", (case_id, text))
        await record(conn, case_id, "operator_replied", actor=f"operator:{operator}")
    return row


async def operator_write(pool, case_id, operator: str, action: str, body: dict):
    """Save a desk action. The conversation stage is left as it is. None if not the owner or opted out."""
    async with pool.connection() as conn, conn.transaction():
        case = await _one(conn, CASE + " WHERE c.id=%s FOR UPDATE OF c", (case_id,))
        if case["operator"] != operator or case["stage"] == "closed" \
                or await opted_out(conn, case["tenant_id"], case["awb"], case["phone_hash"]):
            return None
        number = (await _one(conn, "UPDATE cases SET decision_no=decision_no+1 WHERE id=%s RETURNING decision_no",
                             (case_id,)))["decision_no"]
        return await create_write(conn, tenant_id=case["tenant_id"], case_id=case["id"], ndr_id=case["ndr_id"],
                                  awb=case["awb"], action=action, body=body, decision_no=number,
                                  confirmed_by=f"operator:{operator}")


async def desk_close(pool, case_id, operator: str, note: str) -> bool:
    """The outcome is what was actually booked, if anything was."""
    async with pool.connection() as conn, conn.transaction():
        case = await _one(conn, "SELECT stage, version, operator FROM cases WHERE id=%s FOR UPDATE", (case_id,))
        if case["operator"] != operator or case["stage"] == "closed":
            return False
        write = await _one(conn, "SELECT action FROM tms_writes WHERE case_id=%s AND action IN ('reattempt','address','prepaid','rto')"
                                 " AND status IN ('acknowledged','verified') AND replaced_at IS NULL ORDER BY created_at DESC LIMIT 1",
                           (case_id,))
        outcome = write["action"] if write else "closed_by_desk"
        assert await advance(conn, case_id, case["stage"], "closed", case["version"], outcome)
        await record(conn, case_id, "closed", {"outcome": outcome, "note": note}, actor=f"operator:{operator}")
    return True


# ---- what the desk reads ----

ROW = """SELECT c.id, c.awb, n.brand, n.reason_code AS reason, c.language, c.stage, c.owner, c.operator,
    c.handoff_reason, c.outcome, n.attempt_no, c.created_at, c.tenant_id, c.previous_case_id,
    greatest(c.created_at, c.contacted_at, c.last_customer_at, c.closed_at) AS last_activity,
    (SELECT status FROM tms_writes w WHERE w.case_id=c.id ORDER BY w.created_at DESC LIMIT 1) AS write_status,
    coalesce(n.attempt_no, 0) AS attempt_order,
    EXISTS (SELECT 1 FROM events e WHERE e.case_id=c.id AND e.type='test_data') AS test_data
  FROM cases c JOIN ndrs n USING (tenant_id, ndr_id)"""
LATEST = " AND NOT EXISTS (SELECT 1 FROM cases child WHERE child.previous_case_id = c.id)"
VIEWS = {
    "needs_you": " AND ((c.stage <> 'closed' AND c.owner='human') OR EXISTS (SELECT 1 FROM tms_writes w"
                 " WHERE w.case_id=c.id AND w.status='manual_review'))",
    "waiting": " AND c.stage <> 'closed' AND c.owner='agent'",
    "rescued": " AND (SELECT w.status FROM tms_writes w WHERE w.tenant_id=c.tenant_id AND w.ndr_id=c.ndr_id AND w.action IN"
               " ('reattempt','address','prepaid') AND w.replaced_at IS NULL ORDER BY w.created_at DESC LIMIT 1)"
               " IN ('acknowledged','verified')",
    "closed": " AND c.stage='closed'",
}


async def desk_rows(pool, tenant_id: str, *, view=None, awb=None, reason=None, language=None, brand=None,
                    since=None, until=None, after: tuple | None = None, limit=50) -> list[dict]:
    """One row per NDR (its latest case): second attempts first, then oldest."""
    sql, args = ROW + " WHERE c.tenant_id=%s" + LATEST + VIEWS.get(view, ""), [tenant_id]
    for condition, value in (("c.awb ILIKE %s", awb and f"%{awb}%"), ("n.reason_code = %s", reason),
                             ("c.language = %s", language), ("lower(n.brand) = lower(%s)", brand),
                             ("(n.attempted_at AT TIME ZONE 'Asia/Kolkata')::date >= %s", since),
                             ("(n.attempted_at AT TIME ZONE 'Asia/Kolkata')::date <= %s", until)):
        if value:
            sql, args = f"{sql} AND {condition}", [*args, value]
    if after:  # keyset paging on the same order
        sql += " AND (-coalesce(n.attempt_no, 0), c.created_at, c.id) > (%s, %s::timestamptz, %s::uuid)"
        args += [-after[0], after[1], after[2]]
    sql += " ORDER BY coalesce(n.attempt_no, 0) DESC, c.created_at, c.id LIMIT %s"
    async with pool.connection() as conn:
        return await _all(conn, sql, [*args, limit])


async def brands(pool, tenant_id: str) -> list[str]:
    async with pool.connection() as conn:
        rows = await _all(conn, "SELECT DISTINCT brand FROM ndrs WHERE tenant_id=%s AND brand <> '' ORDER BY brand",
                          (tenant_id,))
    return [r["brand"] for r in rows]


async def desk_row(pool, tenant_id: str, case_id) -> dict | None:
    async with pool.connection() as conn:
        return await _one(conn, ROW + " WHERE c.tenant_id=%s AND c.id=%s", (tenant_id, case_id))


async def conversation(pool, case_id) -> list[dict]:
    """Every message of the chain the case belongs to, oldest first."""
    async with pool.connection() as conn:
        return await _all(conn, "SELECT m.sender, m.body, m.created_at, m.understanding, m.template FROM messages m"
                                " JOIN cases c ON c.id=m.case_id JOIN cases this ON this.tenant_id=c.tenant_id"
                                " AND this.ndr_id=c.ndr_id WHERE this.id=%s ORDER BY m.id", (case_id,))


async def history(pool, case_id) -> tuple[list[dict], list[dict]]:
    """The writes and events of the chain."""
    chain = ("(SELECT c.id FROM cases c JOIN cases this ON this.tenant_id=c.tenant_id AND this.ndr_id=c.ndr_id"
             " WHERE this.id=%s)")
    async with pool.connection() as conn:
        writes = await _all(conn, f"SELECT id, action, status, attempts, body, confirmed_by, last_error, replaced_at"
                                  f" FROM tms_writes WHERE case_id IN {chain} ORDER BY created_at", (case_id,))
        events = await _all(conn, f"SELECT type, actor, detail, created_at FROM events WHERE case_id IN {chain} ORDER BY id",
                            (case_id,))
    return writes, events


async def settle_review(pool, write_id, operator: str, *, reason: str | None = None, booked: dict | None = None) -> None:
    """An operator settles a write under review: found in the TMS (no reason), or released (with one).

    booked: the delivery the TMS does show, so that an earlier booking it replaced counts as live again.
    """
    async with pool.connection() as conn, conn.transaction():
        status, error = ("verified", None) if reason is None else ("rejected", writer.RELEASED)
        write = await _one(conn, "UPDATE tms_writes SET status=%s, last_error=coalesce(%s, last_error), updated_at=now()"
                                 " WHERE id=%s AND status='manual_review' RETURNING case_id, ndr_id, tenant_id, action",
                           (status, error, write_id))
        if not write:
            return
        detail = {"write_id": str(write_id), "action": write["action"]} | ({} if reason is None else {"reason": reason})
        await record(conn, write["case_id"], "write_verified" if reason is None else "write_released", detail,
                     actor=f"operator:{operator}")
        if reason is not None and write["action"] == "reattempt" and booked:
            await conn.execute("UPDATE tms_writes SET replaced_at=NULL WHERE id=(SELECT id FROM tms_writes WHERE"
                               " tenant_id=%s AND ndr_id=%s AND action='reattempt' AND replaced_at IS NOT NULL"
                               " AND body = %s ORDER BY created_at DESC LIMIT 1)",
                               (write["tenant_id"], write["ndr_id"], Jsonb(booked)))


async def write_row(pool, write_id) -> dict:
    async with pool.connection() as conn:
        return await _one(conn, "SELECT id, action, status, attempts, body, confirmed_by, last_error, replaced_at"
                                " FROM tms_writes WHERE id=%s", (write_id,))

