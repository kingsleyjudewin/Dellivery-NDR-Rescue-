# 10 Tests and traceability

## Layers
| Layer | What | Tool | External calls |
|---|---|---|---|
| Rules | `decide`, dates, parser, templates | pytest | None |
| Database | `checks/check_schema.py` | PostgreSQL | None |
| Contract | Responses match `openapi.yaml` | pytest | Fake TMS |
| Failure | Fake TMS returns 429, 500, timeout, and success with a lost response | pytest | Fake TMS |
| AI | 300 gold and 60 new messages | `eval_ai.py` | Real LLM |
| Live | Full conversations through the deployed eval endpoints, then read the TMS | `eval_live.py` | Real LLM and sandbox |

The fake TMS is a test tool and never ships in the app. A live result is the only proof of integration.

**Live test limits:** at 30 calls a minute per key, spread 300 conversations over several sandbox keys. Do not compare gold city or pincode with the sandbox NDR; create NDRs with `POST /v1/sandbox/ndr`.

## Data sets
| Set | Use | Rule |
|---|---|---|
| 279 gold conversations with customer messages | Regression | Score by distinct message too, since only 129 openings differ. Clock fixed at Monday 28 December 2026, 08:00 IST |
| 21 gold conversations with no reply | Timer behaviour | Run through the worker with a controlled clock: one reminder, then desk. Never counted in the 279 |
| 60 hard messages, 15 per language | Main quality number | Written before the prompt is tuned, and never used as examples |

The hard set must include: Tamil in Roman letters, typos, mixed languages, "yes but morning", changed mind, unserved 6-digit pincode, missing landmark, a Sunday request by name, insult with a request, discount demand with injection, a two-message address, "not at home today", and "stop" used three ways.

The gold file and the pilot pack are private: they sit in `tests/data/private/` and `Pilot pack/`, both ignored by git. A test that needs them is skipped, and says so, when they are absent. `tests/data/fixtures/` holds synthetic cases that are committed:

| Fixture | Covers |
|---|---|
| `date_cases.jsonl` | Sunday, month and year changes, `day_of_month`, IST boundary, expired slots |
| `privacy_cases.jsonl` | Phone formats, address signals, opt-out priority, contextless yes |

`check_docs.py` checks that the expected dates obey the window rules. No application code runs these fixtures yet.

Separate boundary tests use their own clocks. Gold labels were spot-checked, not fully re-labelled. Language labels are given, so language accuracy can be scored. Intent is derived from the gold action.

**Report:** action accuracy per language, slot and date accuracy, address field accuracy, wrong writes, wrong opt-outs and wrong handoffs. **A wrong write counts more than a missed one.** Proposed targets: 95% action accuracy per language on the hard set, no wrong writes and no missed opt-outs. With 15 messages per language, one error is 7 points, so report counts beside percentages.

## Traceability
| Status | Meaning |
|---|---|
| DESIGNED | Documented only |
| PARTIAL | Some of it is built and unit tested. The notes below say what is missing |
| UNIT TESTED | The logic in the named Phase 1 module passes its tests. It is not wired to any endpoint, TMS or LLM |
| VERIFIED | Proven against the live TMS. **Nothing has this status** |

| ID | Requirement | Source | Design | Module | Test and pass condition | Status |
|---|---|---|---|---|---|---|
| R1 | Start endpoint | Prompt | 04 | api/eval.py | Exact schema; right opening for 5 reasons in 4 languages | DESIGNED |
| R2 | Message endpoint | Prompt | 04 | api/eval.py | TMS state is correct as soon as the reply returns | DESIGNED |
| R3 | Four languages | Prompt | 05 | agent/understand.py | 95% per language on the hard set | PARTIAL |
| R4a | No double booking if A2 holds | Brief | 07 | tms/writer.py | 100 lost responses, 100 single bookings | DESIGNED |
| R4b | No double booking if A2 fails | Brief | 07 | tms/writer.py | Same, with a fake TMS that ignores keys | DESIGNED |
| R5 | Rate limit and retry | TMS docs | 07 | tms/client.py | Never over 28 a minute; Retry-After obeyed | DESIGNED |
| R6 | Valid dates | Brief | 06 | agent/dates.py | All 7 weekdays by all day words; `date_cases.jsonl`; midnight case | UNIT TESTED |
| R7 | Pincode first | Transcript | 06 | agent/rules.py | No address write without a served result | PARTIAL |
| R8 | Opt-out | Brief | 05, 06 | agent/rules.py, cases/store.py | One reply, case closed, silent afterwards; TMS updated, or retried while silent | PARTIAL |
| R9 | No offers | Brief | 05 | agent/replies.py | No offer in any template or test reply | UNIT TESTED |
| R10 | Privacy | Brief | 05 | agent/privacy.py | No test phone, address or pincode in any actual outbound LLM request body | PARTIAL |
| R11 | Takeover | Brief | 03, 06 | cases/store.py | 200 races through the app, no late reply | DESIGNED |
| R12 | One reminder | Transcript | 06 | worker.py | Controlled clock: one reminder, then desk queue; the 21 gold cases | DESIGNED |
| R13 | Missed webhook | Transcript | 07 | worker.py | Sweep finds the NDR | DESIGNED |
| R14 | Repeated event | Prompt | 03 | cases/store.py | One case | DESIGNED |
| R15 | Timeline | Prompt | 02, 07 | cases/store.py | Lost response shows attempt, unknown, confirmed | DESIGNED |
| R16 | Rescue count and cost | Transcript | 08 | metrics.py | Matches a hand count on 20 cases | DESIGNED |
| R17 | Key kept secret | Prompt | 09 | crypto.py | Key absent from logs, responses and a database dump | DESIGNED |
| R18 | Polite close | Transcript | 06 | agent/rules.py | "stop wasting my time" closes with no opt-out write | PARTIAL |
| R19 | Client note | Public track page | 11 | NOTE.md | One page: done, not done, conflicts, costs | NOT STARTED |
| R21 | Reopening | Decision 25 Dec | 06 | agent/rules.py, cases/store.py | Old case unchanged; linked case only after a shipment check | PARTIAL |
| R22 | Fraud and payment failure reach the desk | Decision 25 Dec | 05, 06 | agent/rules.py | Handoff with reason and audit event; no resolution attempted | PARTIAL |
| R20 | Marks and bonus items | Round 2 brief | | | Brief not supplied | BLOCKED |

The database half of R4, R8, R11, R14 and R21 passes in `check_schema.py`. R4, R11 and R14 stay DESIGNED until the application passes too.

### What Phase 1 covers
| Requirement | Tested now | Still missing |
|---|---|---|
| For R3 | Wording and recognised words exist in four languages | Understanding by LLM; accuracy not measured; native-speaker review |
| For R6 | `tests/test_dates.py` | Slot start times are assumption A5 |
| For R7 | Rules ask for a pincode check before any address write (`tests/test_rules.py`) | The pincode call |
| For R8 | Local detection, rules, database transaction | The transaction in the application, TMS sync and retries |
| For R9 | No offer word in any template (`tests/test_replies.py`) | Replies typed by desk staff are not checked |
| For R10 | Gate and masking (`tests/test_privacy.py`) | Outbound request bodies; redaction stays incomplete |
| For R18 | Rules and gate | A live conversation |
| For R21 | Rules and database link | Store, shipment check |
| For R22 | Rules return a handoff with its reason | Writing the audit event |

The 300-conversation run is a **rules test**: meanings are built by hand from the gold labels, so it says nothing about AI accuracy. It covers 279; the 21 with no reply need the worker.

## Known limitations
- Redaction is incomplete; see "Limits of redaction" in 05. Outbound request payloads are not yet tested, because no LLM client exists.
- Hindi, Hinglish and Tamil words and replies are provisional (U8).
- A changed booking replaces the old one in the shipment read; whether the courier's run also drops it is not visible.
- A failed write was never observed on the sandbox, so that behaviour is only tested against the fake TMS.
- During address collection, a remark with no listed cue is not understood.
- "Valid slot" means allowed by the rules, not confirmed capacity.
- Fraud and payment failures are handed to the desk, not resolved.
- A write confirmed before a STOP is still carried out.

## Requested scenarios
| Scenario | Covered by | | Scenario | Covered by |
|---|---|---|---|---|
| Four languages | R3 | | Several messages at once | Lease test |
| Wrong address, missing pincode | R7 | | Duplicate NDR or webhook | R13, R14 |
| Unserved pincode | R7 | | TMS 500, 429, timeout | R5 |
| Refusal | R1, R2 | | Lost response | R4a, R4b |
| Abuse, off-topic | R18 | | STOP | R8 |
| Changed mind | Rule rows 7, 9 | | Takeover mid-conversation | R11 |
