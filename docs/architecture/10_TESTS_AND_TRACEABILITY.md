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
| 300 gold conversations | Regression | Score by distinct message too, since only 129 openings differ |
| 60 hard messages, 15 per language | Main quality number | Written before the prompt is tuned, and never used as examples |

The hard set must include: Tamil in Roman letters, typos, mixed languages, "yes but morning", changed mind, unserved 6-digit pincode, missing landmark, a Sunday request by name, insult with a request, discount demand with injection, a two-message address, "not at home today", and "stop" used three ways.

Gold labels were spot-checked, not fully re-labelled. Language labels are given, so language accuracy can be scored. Intent is derived from the gold action.

**Report:** action accuracy per language, slot and date accuracy, address field accuracy, wrong writes, wrong opt-outs and wrong handoffs. **A wrong write counts more than a missed one.** Proposed targets: 95% action accuracy per language on the hard set, no wrong writes and no missed opt-outs. With 15 messages per language, one error is 7 points, so report counts beside percentages.

## Traceability
DESIGNED means documented only. No application code exists.

| ID | Requirement | Source | Design | Module | Test and pass condition | Status |
|---|---|---|---|---|---|---|
| R1 | Start endpoint | Prompt | 04 | api/eval.py | Exact schema; right opening for 5 reasons in 4 languages | DESIGNED |
| R2 | Message endpoint | Prompt | 04 | api/eval.py | TMS state is correct as soon as the reply returns | DESIGNED |
| R3 | Four languages | Prompt | 05 | agent/understand.py | 95% per language on the hard set | DESIGNED |
| R4a | No double booking if A2 holds | Brief | 07 | tms/writer.py | 100 lost responses, 100 single bookings | DESIGNED |
| R4b | No double booking if A2 fails | Brief | 07 | tms/writer.py | Same, with a fake TMS that ignores keys | DESIGNED |
| R5 | Rate limit and retry | TMS docs | 07 | tms/client.py | Never over 28 a minute; Retry-After obeyed | DESIGNED |
| R6 | Valid dates | Brief | 06 | agent/dates.py | All 7 weekdays by all day words; midnight case | DESIGNED |
| R7 | Pincode first | Transcript | 06 | agent/rules.py | No address write without a served result | DESIGNED |
| R8 | Opt-out | Brief | 05, 06 | agent/rules.py | TMS updated, one reply, silent afterwards, even if the TMS is down | DESIGNED |
| R9 | No offers | Brief | 05 | agent/replies.py | No offer in any template or test reply | DESIGNED |
| R10 | Privacy | Brief | 05 | agent/privacy.py | No known phone, address or pincode in any LLM request | DESIGNED |
| R11 | Takeover | Brief | 03, 06 | cases/store.py | 200 races through the app, no late reply | DESIGNED |
| R12 | One reminder | Transcript | 06 | worker.py | One reminder, then desk queue | DESIGNED |
| R13 | Missed webhook | Transcript | 07 | worker.py | Sweep finds the NDR | DESIGNED |
| R14 | Repeated event | Prompt | 03 | cases/store.py | One case | DESIGNED |
| R15 | Timeline | Prompt | 02, 07 | cases/store.py | Lost response shows attempt, unknown, confirmed | DESIGNED |
| R16 | Rescue count and cost | Transcript | 08 | metrics.py | Matches a hand count on 20 cases | DESIGNED |
| R17 | Key kept secret | Prompt | 09 | crypto.py | Key absent from logs, responses and a database dump | DESIGNED |
| R18 | Polite close | Transcript | 06 | agent/rules.py | "stop wasting my time" closes with no opt-out write | DESIGNED |
| R19 | Client note | Public track page | 11 | NOTE.md | One page: done, not done, conflicts, costs | NOT STARTED |
| R20 | Marks and bonus items | Round 2 brief | | | Brief not supplied | BLOCKED |

The database half of R4, R11 and R14 already passes in `check_schema.py`. They stay DESIGNED until the application passes too.

## Requested scenarios
| Scenario | Covered by | | Scenario | Covered by |
|---|---|---|---|---|
| Four languages | R3 | | Several messages at once | Lease test |
| Wrong address, missing pincode | R7 | | Duplicate NDR or webhook | R13, R14 |
| Unserved pincode | R7 | | TMS 500, 429, timeout | R5 |
| Refusal | R1, R2 | | Lost response | R4a, R4b |
| Abuse, off-topic | R18 | | STOP | R8 |
| Changed mind | Rule rows 5, 6 | | Takeover mid-conversation | R11 |
