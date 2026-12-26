# 04 API contracts

`openapi.yaml` holds the schemas. This file adds behaviour.

## Evaluation endpoints
Enabled by `EVAL_ENDPOINTS_ENABLED=true`; otherwise 404. No login, because the contract has none. Request bodies are capped at 16 KB, so that 2,000 characters in any of the four languages fit. Each address may make 60 requests a minute.

### POST /api/eval/conversations
1. Hash the key to get the tenant. Store it encrypted, expiring 7 days after last use.
2. `GET /v1/ndr?awb=` with that key. Take the latest NDR.
3. If an open case exists with no customer reply, return it with its first messages, so a retried request is harmless.
4. If one exists with replies, close it as `superseded` and start a linked one, so the same AWB can be tested again. The booking guard still holds.
5. If the customer has opted out, return an id and an empty `messages` list.
6. Otherwise send the opening message for the reason and language.

| Case | Response |
|---|---|
| Success | 200 |
| Key refused by the TMS | 401 |
| AWB not found | 404 |
| TMS unavailable for the whole time budget | 503 |

### POST /api/eval/conversations/{id}/messages
Runs `handle_message`. A closed conversation's id keeps working: it is handled by the newest linked case (06). Returns when the write is accepted or rejected, or the budget ends.

| Case | Response |
|---|---|
| Normal | 200 with one or more messages |
| STOP | 200 with one confirmation. Local suppression is already committed |
| Opted out earlier, or a human owns the case | 200 with `{"messages": []}` |
| Write still uncertain | 200 with "We have noted this and will confirm shortly" |
| Empty text or over 2,000 characters | 422 |
| Unknown id | 404 |

`EVAL_BUDGET_SECONDS` defaults to 70: longer than the TMS's one-minute rate window, so a write in a burst is sent before the reply instead of after it. In a test of 20 conversations at once on one key, 50 s left 7 bookings unsent at the last reply and 70 s left none, with a slowest reply of 60 s. The real evaluator timeout is unknown (U3).

**Security note:** the conversation id is a random UUID and is the only credential on the second endpoint, because the contract allows nothing else.

## Other endpoints
| Method and path | Access | Effect |
|---|---|---|
| GET /healthz | Public | Database reachable, last worker run |
| GET, POST /api/chat/{token} | Signed link | Customer chat page; same handler as eval. At most 20 customer messages per order in 10 minutes (429); STOP is not counted |
| POST /api/hooks/ndr/{secret} | Secret path | Hint only: reads the AWB, then fetches the NDR from the TMS |
| POST /api/desk/login | Password | Sets a signed cookie holding the operator name. The reviewer password gives the name `reviewer`: it may read, take over and, on a case it holds, reply, hand back and close. Actions, check and release are refused (403). It sees no phone number. Its chat link hides phone numbers, lasts 12 hours and ends when that password changes |
| GET /api/desk/cases, /cases/{id} | Cookie | List and detail |
| POST /api/desk/cases/{id}/takeover | Cookie | 409 with the owner's name if already taken |
| POST /api/desk/cases/{id}/messages | Cookie, owner | Manual reply; refused after opt-out |
| POST /api/desk/cases/{id}/actions | Cookie, owner | A TMS action through the same writer |
| POST /api/desk/cases/{id}/handback | Cookie, owner | Agent resumes |
| POST /api/desk/cases/{id}/close | Cookie, owner | Closes with a note |
| GET /api/desk/metrics | Cookie | Metrics in 08 |

The case detail also returns `opted_out` and `chat_path`, the customer's signed chat link. For the reviewer it also returns `limit`, the reason the console shows beside the controls that are off. The desk shows only the desk tenant's cases. Login is limited to 10 tries a minute per address.

Errors are `{"error": {"code", "message", "request_id"}}`. They never contain a key, phone number, address or stack trace. There is no version prefix: the console ships with the API, and the evaluation paths are fixed.
