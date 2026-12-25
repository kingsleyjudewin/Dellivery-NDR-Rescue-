# 02 System design

## Principles
1. The database refuses bad states. Code is the second line of defence.
2. The LLM describes what the customer said. It never decides what happens.
3. No database lock is held during a TMS or LLM call.
4. The outcome of a write is unknown from the moment it is sent until there is evidence.
5. The TMS owns shipment truth. Local shipment data is a dated copy.
6. The evaluator, the chat page and the tests use the same code path.

## Modules
| Module | Owns | Public functions | Must not |
|---|---|---|---|
| `api/eval.py`, `chat.py`, `desk.py`, `hooks.py` | HTTP, validation, access | Routes | Contain business rules |
| `cases/desk.py` | What an operator may do | `take_over`, `reply`, `act`, `hand_back`, `close` | Hold SQL |
| `cases/service.py` | The order of steps for a message, carrying out `decide`'s actions | `start_case`, `handle_message`, `take_over`, `hand_back` | Hold rules or SQL |
| `cases/store.py` | All case SQL, stage changes, leases, events | `lease`, `advance`, `send_guarded`, `record` | Call the network |
| `agent/privacy.py` | What may leave the server | `prepare(text, case)` | Let unmasked text through |
| `agent/understand.py` | The LLM call | `understand(masked, context)` | Read the database |
| `agent/backup.py` | Word matching when the LLM fails | `recognise(text, confirming)` | Guess between two meanings |
| `agent/address.py`, `dates.py` | Parsing and validation | `parse_address`, `resolve_date` | Do I/O |
| `agent/rules.py` | Every business decision and draft patching | `decide(understanding, context)` | Do I/O. It is a pure function |
| `agent/replies.py` | Approved wording | `render(template, language, params)` | Accept free text from the LLM |
| `tms/client.py`, `limiter.py` | HTTP, limits, error classes | `get_ndr`, `get_shipment`, `get_pincode`, `post_action` | Know about cases |
| `tms/writer.py`, `verify.py` | The write protocol | `run(write_id, deadline)` | Create a write without a saved row |
| `worker.py` | Polling, reminders, retries, purge | `loop()` | Have its own rules |
| `metrics.py` | Metric queries | `summary(filters)` | Be used for decisions |
| `logs.py` | Removes keys and numbers from log lines | `setup`, `redact` | |
| `crypto.py` | Encryption and hashing | `encrypt`, `decrypt`, `phone_hash` | Log inputs |

Allowed direction: `api, worker → cases.service → agent, tms, cases.store → db`. `agent` and `tms` never import each other.

## Domain
| Concept | Stored as | Identity | Owner of truth |
|---|---|---|---|
| Shipment | Not stored; read from the TMS | awb | TMS |
| NDR | `ndrs` | tenant, ndr_id | TMS |
| Recovery case with its conversation | `cases` | uuid, linked by `previous_case_id` | This system |
| Message | `messages` | id | This system |
| Recovery action, TMS operation | `tms_writes` (one concept) | uuid | This system, reconciled with the TMS |
| Timeline event | `events` | id | This system |
| Opt-out | `opt_outs` | tenant, phone hash | Both; local blocks at once |
| Intent, entities | JSON on the message | none | Value object |
| Brand, assignment, analytics snapshot | Columns or queries | none | No table needed |

Shipment status and case stage never share a field. A shipment can be "out for delivery" while its case is closed.

**Aggregate:** a case with its messages, writes and events. All changes go through `cases/store.py`. Reopening adds a case; it never edits a closed one.

**Invariants, enforced by the database:** one open case per NDR; one live re-attempt per NDR; a closed case has an outcome; at most one reminder; events cannot be edited.

## Handling one message
`handle_message(case_id, text, client_id)`:
1. Follow `case_id` to the newest linked case. A `client_id` already seen for this NDR returns the earlier replies (`messages.reply_to` links them).
2. Save the message.
3. `privacy.prepare` returns a local result or masked text. If the result is `opt_out`, run the opt-out transaction (06), run the outbox row through `writer.run` until settled or out of time, and return the confirmation either way. No lease is needed.
4. Take the processing lease (90 seconds). The lease is taken on the first case of the chain, so linked cases share it. If another message holds it, wait up to the time budget.
5. If a human owns the case or the customer is opted out, record and return no messages.
6. If there is masked text, call `understand` and validate the result.
7. Patch the draft, build `DecisionContext`, call `rules.decide`. For check_pincode or check_shipment, call the TMS, update the context and decide again. For new_case, create the linked case and continue on it.
8. If there is a write: in one transaction check owner and version, add 1 to `decision_no`, insert the `tms_writes` row, set `executing`.
9. `writer.run` until settled or out of time.
10. `send_guarded`: in one transaction check owner, version and opt-out, insert the reply, update the stage, add events.
11. Release the lease.

## Events
Events are a durable timeline, not a message bus. Each is written in the same transaction as the change it describes.

Fields: `id` (order), `case_id`, `type`, `actor`, `detail`, `request_id` (correlation), `created_at`. `detail.write_id` links the events of one write.

| Type | When |
|---|---|
| ndr_received, contacted, reminder_sent | Case starts, first message, reminder |
| customer_replied, understood, asked_again | Each message and how it was read |
| information_checked | Pincode or date validated, with result |
| confirmed | Customer said yes to exact details |
| write_requested, write_attempted, write_unknown, write_acknowledged, write_verified, write_rejected, write_review | Each step of a write |
| opted_out, handed_to_desk, taken_over, handed_back, closed, case_linked | Ownership and end |

**Guarantees:** NDR intake and writes are at-least-once with duplicates removed (`ndrs` primary key, `idempotency_key`). Nothing here claims exactly-once across systems. There is no replay: state lives in tables, not in events. Failed work never disappears; it ends in `manual_review` in the desk queue.
