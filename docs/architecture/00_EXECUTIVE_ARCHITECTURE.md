# Dellivery Rescue: architecture

Single source of truth for building the product. Read this file first.

**Status, 26 Dec 2026:** built and deployed: both evaluation endpoints, the TMS client and writer, the AI step, the worker, the desk console and the chat page. What is proven, offline and live, is in `10_TESTS_AND_TRACEABILITY.md`; a shorter picture of the code is `ARCHITECTURE.md` in the repository root.

## The system in one paragraph
A failed delivery arrives from the TMS. The agent messages the customer in their language, works out what they want, repeats it back with a real date or address, and waits for a yes. Code then writes one change to the TMS, confirms it, and only then tells the customer. The NDR desk can see everything and take over at any time.

## The one rule
**The customer is never told something the TMS has not accepted.** If the outcome is uncertain, the agent says so. An opt-out confirmation promises only what this system controls: that it sends no more messages.

## Final decisions
| Area | Decision | Why | ADR |
|---|---|---|---|
| Style | One modular Python app | One person, about 30 hours, 2,000 NDRs | 001 |
| Backend | FastAPI, Pydantic, psycopg 3, plain SQL | Async waits on TMS and LLM; strict schemas; no ORM to explain | 002 |
| Console | React, TypeScript, Tailwind, TanStack Query, built to static files and served by FastAPI | One deployment, no CORS | 002 |
| Database | PostgreSQL, 8 tables | Guarantees held by constraints, not by code | 003 |
| AI | One structured LLM call per message; replies are approved wording | Accurate on open phrasing, unable to make promises | 004 |
| TMS writes | Save first, stable key, retry the same request, read back | Lost responses must not double-book | 005 |
| Background work | A loop in the same process, with Postgres as the work list | No Redis; survives restarts | 006 |
| Hosting | One free web instance, a free pinger and a free Postgres | Total cost must be ₹0; free servers sleep | see 09 |

## Decisions that differ from the request
| Requested | Decision | Reason |
|---|---|---|
| 14-state machine | 5 stages, plus separate owner and write status | One combined list cannot express "human owns it while a write is uncertain" |
| LLM writes replies | Approved wording in four languages | A 10% discount offered by staff was billed back; wording is also faster and free |
| LLM confidence score | An explicit "unclear" result and a confirmation step | A model's own score is not calibrated; the customer's yes is better evidence |
| LLM extracts addresses | Local parser and one question per missing field | Legal bars addresses from third-party AI logs |
| Outbox and event bus | `tms_writes` is the outbox; `events` is a log | Nothing else consumes events |
| 25 documents | 12, plus diagrams, schema, API and ADRs | Repeated text drifts apart; the map below shows where each topic lives |
| Voice | Excluded | Only reconsider if the official brief gives it marks and R1 to R14 pass live |

## Document map
| File | Holds | Replaces requested files |
|---|---|---|
| 01_GROUND_TRUTH.md | Evidence, assumptions, unknowns, risks | 01, 23, 24 |
| 02_SYSTEM_DESIGN.md | Principles, modules, domain, events | 02, 03, 04, 05, 12 |
| 03_DATA_MODEL.md, schema.sql | Tables, constraints, indexes, retention | 06 |
| 04_API_CONTRACTS.md, openapi.yaml | Every endpoint | 07 |
| 05_AGENT.md, replies.yaml, vocabulary.yaml | Approved wording, recognised words, privacy gate, LLM call, prompt, languages | 08 |
| 06_RECOVERY_RULES.md | Stages, transitions, workflows, dates | 09 |
| 07_TMS_RELIABILITY.md | Client, limits, write protocol | 10, 11 |
| 08_CONSOLE_AND_METRICS.md | Screens, metric definitions | 14, 15 |
| 09_OPERATIONS.md | Security, monitoring, performance, failures, hosting | 13, 16, 17, 19, 22 |
| 10_TESTS_AND_TRACEABILITY.md | Tests, requirement matrix | 18, 21 |
| 11_PLAN_AND_REVIEW.md | Build order, reviews, gates | 20 |
| DIAGRAMS.md | Stages, failure reasons, finding failures, write status; the other diagrams are in ARCHITECTURE.md | diagrams/ |
| decisions/ | ADR 001 to 006 | same |
| checks/ | Scripts that test the schema and these documents | |

## Rules for anyone changing the code
1. Read this file, `02`, and the document for the module you are changing.
2. Only `app/tms/` may call the TMS. Only `app/agent/understand.py` may call the LLM.
3. Only `app/cases/store.py` may change `stage`, `owner` or `outcome`.
4. Business rules live in `app/agent/rules.py`, never in prompts, routes or React.
5. Do not change the two `/api/eval/` contracts.
6. Do not add a dependency, table, stage or endpoint without updating the matching document.
7. Every behaviour change comes with a test.
8. Never call a feature verified without a result from the live sandbox.
9. If the code and these documents disagree, stop, decide which is right, and fix both in one commit.
