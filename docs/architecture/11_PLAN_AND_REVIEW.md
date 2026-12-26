# 11 Build plan, reviews and gates

The five-day plan does not apply. Submission closes **Sat 26 Dec 2026, 11:59 PM IST**.

## Order of work
| # | Step | Depends on | Done when | By |
|---|---|---|---|---|
| 1 | Run the TMS probe; fill in U1 and U2 | None | `client.py` and `verify.py` shapes known | Fri 7 PM |
| 2 | Repo, `schema.sql`, blank deploy, `/healthz` | None | Live link answers | Fri 7:30 PM |
| 3 | TMS client, limiter, writer, fake TMS | 1, 2 | R4 and R5 pass | Fri 10 PM |
| 4 | Dates, parser, privacy gate, rules, replies | 2 | R6 to R9 and R18 pass | Sat 12 AM |
| 5 | LLM call, eval endpoints, first gold run | 3, 4 | Gold set runs; failures listed | Sat 1 AM |
| 6 | Sleep | | | Sat 7 AM |
| 7 | Hard set, fixes, live run | 5 | R1 to R10 pass on the live link | Sat 10 AM |
| 8 | Inbox, case page, takeover, timeline | 7 | R11 and R15 pass | Sat 2 PM |
| 9 | Sweep, reminder, results page | 8 | R12 to R14 and R16 pass | Sat 4 PM |
| 10 | Full live run; fixes only | 9 | Results saved in the repo | Sat 6 PM |
| 11 | Client note, README, demo | 10 | R19 done | Sat 8 PM |
| 12 | Submit, then rehearse | 11 | Submitted | Sat 10 PM |

**Cut in this order if late:** webhook, results page, filters, chat page, reminder. **Never cut:** write protocol, opt-out, privacy gate, eval endpoints, takeover.

**Voice** starts only if the official brief gives it marks and step 9 is finished by 2 PM. Otherwise it stays out.

Priority: P0 is steps 1 to 7. P1 is 8 and 10. P2 is 9 and 11. P3 is voice. Excluded: microservices, Redis, vector stores, multi-agent systems and model training.

## Independent reviews
| Review | Weakness found | Change made | Guarding test |
|---|---|---|---|
| Architect | "Recovery case" and "conversation" were separate but always one to one | Merged into `cases` | Schema check |
| Architect | 14 states mixed three ideas | Stage, owner and write status separated | Transition tests |
| Distributed systems | A crash between sending and saving looked like "not sent" | Status becomes unknown before sending | Kill the process mid-write |
| Distributed systems | A 4xx on a retry was treated as "nothing happened" | Read back first, then manual_review | Fake TMS: lost success, then 409 |
| Distributed systems | An unexpected second booking was only blocked in code | Unique index | 20 parallel bookings |
| Distributed systems | Safety depended entirely on the TMS deduplicating | Fallback mode and R4b | Fake TMS that ignores keys |
| Performance | Full history sent with each LLM call | Last question only | Token count in `llm_calls` |
| Performance | Background sweep could starve customers of TMS calls | 12 a minute cap, customers first | Limiter test |
| Security | The LLM was to extract addresses | Local parser | R10 |
| Security | Webhook content was trusted | Used as a hint only | Forged webhook test |
| Security | Old eval keys were kept | Deleted after 7 days | Expiry test |
| Evaluator | Retesting an AWB would return the old, closed conversation | A new case replaces it | Same AWB twice |
| Evaluator | "kal" on a Saturday would be rejected | Offer the next valid day | R6 |
| Evaluator | Address wording stored outside the repo | `replies.yaml` | All four languages checked |

## Gates
As judged on 25 December, before the code existed, with what changed by 27 December.
| Gate | 25 December | 27 December |
|---|---|---|
| 1 Requirement coverage | Pass for known requirements | The brief arrived on 26 December; see the root README |
| 2 Domain correctness | Pass | Unchanged |
| 3 Integration correctness | Open | Closed: the sandbox was probed and used live |
| 4 AI safety | Pass by design | Unchanged: the model cannot act |
| 5 Reliability | Database part tested | Application tests pass, including 100 lost responses |
| 6 Security | Pass for a pilot | Unchanged: a shared desk password is not production grade |
| 7 Performance | Pass by design | Times measured in `docs/EVAL_AI.md` and `EVAL_LIVE.md`; no load test on the host |
| 8 Testability | Pass | Unchanged |
| 9 Feasibility | At risk | Built in the time |
| 10 Consistency | Pass | Checked by `checks/check_docs.py` |
