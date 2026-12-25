"""Metrics as defined in 08. Desk traffic only. Counts NDRs, not cases: a chain counts once."""
import statistics
from datetime import date

from psycopg.rows import dict_row


RATE_FROM = 30  # below this many contacted, only counts are shown
# Prices from 09, read on 25 Dec 2026. The exchange rate is an assumption and is shown with the number.
INR_PER_USD = 90.0  # the assumption 09 states
USD_PER_MILLION_IN, USD_PER_MILLION_OUT = 0.25, 1.50
WHATSAPP_INR_PER_MESSAGE = 0.115  # before GST, from Meta's India rate card. An estimate: nothing is sent yet
RESCUE_ACTIONS = ("reattempt", "address", "prepaid")

FILTER = (" n.tenant_id = %(tenant)s AND (%(since)s::date IS NULL OR (n.attempted_at AT TIME ZONE 'Asia/Kolkata')::date >= %(since)s)"
          " AND (%(until)s::date IS NULL OR (n.attempted_at AT TIME ZONE 'Asia/Kolkata')::date <= %(until)s)"
          " AND (%(brand)s::text IS NULL OR lower(n.brand) = lower(%(brand)s))")

PER_NDR = """
SELECT n.ndr_id, n.reason_code,
  bool_or(c.contacted_at IS NOT NULL) AS contacted,
  EXISTS (SELECT 1 FROM messages m JOIN cases x ON x.id=m.case_id
          WHERE x.tenant_id=n.tenant_id AND x.ndr_id=n.ndr_id AND m.sender='customer') AS replied,
  (array_agg(c.language ORDER BY c.created_at DESC))[1] AS language,
  (array_agg(c.outcome ORDER BY c.closed_at DESC) FILTER (WHERE c.outcome IS NOT NULL))[1] AS outcome,
  bool_and(c.stage = 'closed') AS closed,
  count(*) FILTER (WHERE c.stage <> 'closed' AND c.owner='human' AND c.operator IS NULL) AS queued,
  bool_or(c.operator IS NOT NULL) AS desk_touched,
  bool_or((c.stage <> 'closed' AND c.owner='human') OR EXISTS (SELECT 1 FROM tms_writes w WHERE w.case_id=c.id
          AND w.status='manual_review')) AS needs_you,
  (SELECT w.status FROM tms_writes w WHERE w.tenant_id=n.tenant_id AND w.ndr_id=n.ndr_id
      AND w.action = ANY(%(rescue)s) AND w.replaced_at IS NULL ORDER BY w.created_at DESC LIMIT 1) AS rescue_status,
  (SELECT count(*) FROM tms_writes w WHERE w.tenant_id=n.tenant_id AND w.ndr_id=n.ndr_id AND w.status='unknown') AS unknown,
  extract(epoch FROM max(c.closed_at) FILTER (WHERE c.outcome <> 'superseded') - min(c.contacted_at)) / 60 AS minutes
FROM ndrs n LEFT JOIN cases c USING (tenant_id, ndr_id)
WHERE """ + FILTER + " GROUP BY n.tenant_id, n.ndr_id, n.reason_code"

USAGE = """
SELECT coalesce(sum(l.input_tokens),0) AS tokens_in, coalesce(sum(l.output_tokens),0) AS tokens_out
FROM llm_calls l JOIN cases c ON c.id=l.case_id JOIN ndrs n USING (tenant_id, ndr_id) WHERE""" + FILTER

SENT = """SELECT count(*) AS n FROM messages m JOIN cases c ON c.id=m.case_id JOIN ndrs n USING (tenant_id, ndr_id)
WHERE m.sender <> 'customer' AND""" + FILTER


def _rate(rescued: int, contacted: int) -> float | None:
    return round(rescued / contacted, 3) if contacted >= RATE_FROM else None


def _groups(rows: list[dict], key) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for row in rows:
        if row["contacted"]:
            groups.setdefault(key(row), []).append(row)
    out = []
    for name, members in sorted(groups.items()):
        rescued = sum(m["rescued"] for m in members)
        out.append({"key": name, "contacted": len(members), "rescues_booked": rescued, "rate": _rate(rescued, len(members))})
    return out


async def summary(pool, tenant: str, since: date | None = None, until: date | None = None,
                  brand: str | None = None) -> dict:
    args = {"tenant": tenant, "since": since, "until": until, "brand": brand or None, "rescue": list(RESCUE_ACTIONS)}
    async with pool.connection() as conn:
        cursor = conn.cursor(row_factory=dict_row)
        rows = await (await cursor.execute(PER_NDR, args)).fetchall()
        usage = await (await cursor.execute(USAGE, args)).fetchone()
        sent = (await (await cursor.execute(SENT, args)).fetchone())["n"]
    for row in rows:
        row["rescued"] = row["rescue_status"] in ("acknowledged", "verified")
    contacted = sum(r["contacted"] or False for r in rows)
    rescued = sum(r["rescued"] for r in rows)
    minutes = [float(r["minutes"]) for r in rows if r["closed"] and r["minutes"] is not None]
    llm = (usage["tokens_in"] * USD_PER_MILLION_IN + usage["tokens_out"] * USD_PER_MILLION_OUT) / 1e6
    cost = llm * INR_PER_USD + sent * WHATSAPP_INR_PER_MESSAGE  # hosting is on free plans
    return {
        "ndrs": len(rows), "contacted": contacted, "replied": sum(r["replied"] for r in rows),
        "rescues_booked": rescued, "rescue_rate": _rate(rescued, contacted),
        "delivered": None,  # the TMS has not been seen to report a delivery (U6)
        "returns": sum(r["outcome"] == "rto" for r in rows),
        "opted_out": sum(r["outcome"] == "opted_out" for r in rows),
        "needs_you": sum(r["needs_you"] or False for r in rows),
        "desk_queue": sum(r["queued"] for r in rows), "unknown_writes": sum(r["unknown"] for r in rows),
        "median_minutes_to_resolve": round(statistics.median(minutes), 1) if minutes else None,
        "cost_per_rescue_inr": round(cost / rescued, 2) if rescued else None,
        "messages_sent": sent,
        "cost_basis": f"Estimate. {sent} outgoing messages at ₹{WHATSAPP_INR_PER_MESSAGE} each before GST (Meta's India"
                      f" WhatsApp rate card; the pilot uses a web chat page, so nothing was billed), plus model tokens at"
                      f" paid-tier prices at ₹{INR_PER_USD:.0f} to the dollar (assumed). Hosting is ₹0 on free plans.",
        "by_reason": _groups(rows, lambda r: r["reason_code"]),
        "by_language": _groups(rows, lambda r: r["language"]),
        "by_resolver": _groups([r for r in rows if r["closed"]], lambda r: "desk" if r["desk_touched"] else "agent"),
    }
