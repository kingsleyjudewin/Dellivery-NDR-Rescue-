# 07 TMS integration

Only documented endpoints are used. Real response shapes are in `TMS_FINDINGS.md`. All response reading lives in `tms/client.py` and `tms/verify.py`.

## Client
| Setting | Value |
|---|---|
| Base | `TMS_BASE_URL`, `Authorization: Bearer` |
| HTTP | One shared `httpx.AsyncClient`, 10 connections |
| Timeouts | Connect 3 s, whole request 10 s |
| Backoff | Random between 0 and min(8, 0.5 × 2^n) seconds |
| Logs | Method, path without AWB, status, time, attempt. Never the key or body |

### Calls per conversation
| Flow | Calls without failures |
|---|---|
| Start | 1 (`GET /v1/ndr?awb=`) |
| Re-attempt, prepaid, return, opt-out | 2 (write, read back) |
| Address | 3 (pincode, write, read back) |

A wrong pincode length is caught locally and costs no call. Served and unserved pincodes are cached for 24 hours; errors are not cached.

## Rate limit
The limit is 30 per minute per key. The evaluator may read the TMS with the same key, so our count is not the whole count.

- In-memory limiter per tenant: 28 in any 60 seconds.
- Customer work goes first. Background work may use at most 12 per minute.
- On 429, wait for Retry-After (60 seconds if missing) and pause that tenant's background work.
- One process is assumed. With two or more, move the counter to Postgres.

## Errors
| Result | Reads | Writes |
|---|---|---|
| 2xx | Done | acknowledged |
| 401, 403 | Stop, alert | rejected, desk |
| 404 | Stop | rejected, desk |
| Other 4xx, first attempt | Stop | rejected; ask the customer to correct it |
| Other 4xx after an unknown attempt | | Read back; if no match, manual_review |
| 429 | Wait, retry | Status returns to what it was; wait, retry |
| 5xx, timeout, dropped connection | Retry | Stays unknown; retry with the same key and body |

The second 4xx row matters: the first try may have worked, so a refusal of the second does not prove that nothing happened.

## Write protocol
| Status | Meaning | Customer hears |
|---|---|---|
| pending | Saved, not sent | Nothing |
| unknown | Sent, no usable answer | "We have noted this and will confirm shortly" |
| acknowledged | The TMS returned 2xx | "Booked" |
| verified | A read shows the change | "Booked" |
| rejected | The TMS refused it | What needs correcting |
| manual_review | Cannot be settled | Desk follows up |

```text
run(write, deadline):
  in one transaction: attempts += 1, status = unknown, add event write_attempted
  send body with the saved idempotency_key
  2xx          -> acknowledged, reply; the worker then reads back -> verified (inline if no worker runs)
  4xx          -> table above
  429 / 5xx / no answer -> wait, repeat until deadline
  at deadline  -> leave as is; the worker continues
```
Status becomes `unknown` **before** sending. If the process dies mid-request, the record is already correct and the worker picks it up.

**The key** is `sha256(tenant, ndr_id, action, sorted JSON body, decision_no)`, saved with the write. Every retry sends the same key and the same bytes. A new customer decision gets a new number and key.

**Does the TMS already have it?** Evidence, strongest first:
1. The shipment read shows this date and slot, address, payment mode or status: verified.
2. The same key and body return 2xx: acknowledged. This relies on Karan's statement that the TMS dedupes by key (A2).
3. Neither: unknown. The worker tries for 30 minutes, then manual_review.

**Read-back disagrees after a 2xx:** read again after 5 and 30 seconds. If it still disagrees, set manual_review and alert the desk, because the customer has already been told.

**If the probe disproves A2,** set `TMS_KEYS_DEDUPE=false`. An unknown `reattempt` is then never resent: read back up to three times, then go to the desk. A missed booking costs less than a double one. Tests R4a and R4b cover both versions.

**Opt-out** is an outbox write. It is saved together with the local suppression (06), retried in the request with the same key until the time budget ends, then by the worker, like any write. The customer gets the confirmation either way. Its failure changes nothing locally.

**The last guard** is the `one_live_reattempt` index. It allows one booking per NDR that is neither rejected nor replaced, even if every line above has a bug.

## Timeline
Each attempt, unknown, acknowledgement and verification is a new event with its own time. A late result adds an event and never edits an old one. The console shows "Requested 14:02, no answer 14:02, confirmed 14:03".

## Finding new NDRs
1. The worker reads `GET /v1/ndr?status=open` page by page until `next_page` is null, and starts the next pass 20 minutes after it started the last, whether or not anyone is using the app. A sweep of 2,000 takes 40 calls, about 3.5 minutes at 12 per minute. Only NDRs not already known (ids held in memory) reach the database. A new one is contacted within 30 minutes if the host is awake, a place is free under the limit and the TMS answers.
2. Page order is not documented. Rows can move between pages, so duplicates are ignored and a missed row is caught by the next sweep.
3. The webhook has no documented signature. It is only a hint: take the AWB and fetch the NDR from the TMS.
4. Failures from the last 24 hours are contacted before older ones; within each, brands share places and second attempts go first.
