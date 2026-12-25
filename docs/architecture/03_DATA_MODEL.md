# 03 Data model

`schema.sql` is the definition. This file explains it. `checks/check_schema.py` tests it.

| Table | Purpose | Written by | Kept |
|---|---|---|---|
| tenants | One row per TMS key | Eval start, app start | Encrypted eval key deleted 7 days after last use |
| ndrs | Copy of the TMS event | Intake | Encrypted personal data deleted 30 days after the case closes |
| cases | Recovery state; `previous_case_id` links a later attempt to the closed one | `cases/store.py` | Pilot length; address in `draft` cleared at close |
| messages | Conversation | `cases/store.py` | Body replaced with "(deleted)" after 30 days |
| tms_writes | Writes and retry list | `tms/writer.py` | Address body cleared after 30 days; the rest kept as audit |
| events | Timeline | `cases/store.py` | Pilot length |
| opt_outs | Do-not-contact list | Opt-out step | Permanent, hash only |
| llm_calls | Cost and quality | `understand.py` | 30 days, masked text only |

Retention periods are proposals for Dellivery's legal team to confirm.

## Duplicate and concurrency protection
| Problem | Protection | Checked |
|---|---|---|
| Same NDR twice | Primary key `(tenant_id, ndr_id)` with ON CONFLICT DO NOTHING | Yes |
| Same AWB, later NDR | Separate row; the latest `attempted_at` is used | Q1 |
| Two open cases | `cases_one_open` | Yes |
| Link to another NDR or tenant | Composite foreign key on `previous_case_id` | Yes |
| Reply after opt-out | Opt-out bumps `version`; every send checks `opt_outs` | Yes |
| Two bookings | `one_live_reattempt` | Yes, 20 at once |
| Two messages at once | Lease on `cases` | Yes, 20 at once |
| Crash while holding the lease | It expires after 90 seconds | Yes |
| Agent replies after takeover | Guarded insert on owner and version | Yes, both orders forced; races |
| Two operators | `UPDATE ... WHERE operator IS NULL` | Yes |

Default isolation (READ COMMITTED) is enough because each guard is a single statement or a unique index.

## Queries and their indexes
| Query | Index |
|---|---|
| Q1 Latest NDR for an AWB | `ndrs_by_awb` |
| Q2 Open cases waiting for customers; Q4 desk queue (`owner='human' AND operator IS NULL`) | `cases_queue` |
| Q3 Reminders and handoffs now due | `cases_due` (partial) |
| Q5 Writes to retry or verify | `tms_writes_due` (partial) |
| Q6 Timeline and messages | `events_by_case`, `messages_by_case` |

```sql
-- Q5: the worker claims writes without blocking others
UPDATE tms_writes SET next_try_at = now() + interval '120 seconds'
WHERE id IN (SELECT id FROM tms_writes
             WHERE status IN ('pending','unknown','acknowledged') AND next_try_at <= now()
             ORDER BY next_try_at LIMIT 5 FOR UPDATE SKIP LOCKED)
RETURNING id;
```

Dashboard totals scan `cases` for one tenant. At pilot size this needs no summary table. Lists use keyset paging on `(created_at, id)`, 50 rows.

**Opt-out outbox:** the `opt_out` row in `tms_writes` is inserted in the same transaction as the `opt_outs` row and the case closure.

**JSONB** is used only for data that is stored and shown whole: `draft`, `body`, `evidence`, `understanding`, `detail`. Nothing filters on it.

**Pool:** 10 connections. Bulk intake inserts one page of 50 per statement.
