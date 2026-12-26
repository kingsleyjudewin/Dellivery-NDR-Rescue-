# Dellivery Rescue

Recovers failed deliveries (NDRs) by chat, in English, Hindi, Hinglish and Tamil. A pilot on the TMS sandbox:
it has a web chat page and sends nothing to phones. A booked rescue is not a confirmed delivery.

**Live link:** <https://dellivery-rescue.onrender.com> (desk at `/desk`; a sleeping free server takes about a minute to wake)

Discovery note: `docs/discovery.md`. Note to the client: `NOTE.md`.

## Architecture
1. One Python app (FastAPI) serves the API, the desk console (React) and the customer chat page.
2. PostgreSQL holds 8 tables; constraints, not only code, stop duplicate open cases and live bookings.
3. A privacy gate keeps phone numbers and addresses away from the model; addresses are parsed locally.
4. One model call per message returns labels only (Gemini, then Groq if a key is set, then a word list).
5. Fixed rules (`app/agent/rules.py`) decide what happens; replies are approved wording.
6. Only `app/cases/store.py` changes a case's stage, owner or outcome.
7. Each TMS write is saved first, sent with a stable key, then read back.
8. A rate limiter keeps each TMS key under its limit, with places reserved for customers' writes.
9. A worker in the same process retries writes, sends one reminder, hands silent cases to the desk and purges.
   Every 20 minutes, even when idle, it reads new NDRs; known ids are held in memory so an empty read costs no database query.
10. One instance. The desk takes over by changing the case owner; the agent then stays silent.

Design documents: `docs/architecture/`. A walk through the code: `docs/WALKTHROUGH.md`. Demo: `docs/DEMO.md`.

## Run
Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 24.

    docker compose up -d --wait
    cp .env.example .env    # then fill in the empty values
    (cd web && npm ci && npm run build)
    uv run --env-file .env uvicorn app.main:app
    # http://127.0.0.1:8000/desk   sign in with any name and DESK_PASSWORD

Demo data (writes to sandbox NDRs of its own tenant): `uv run python scripts/seed_demo.py`, then `--serve`.
Deploying at ₹0: `docs/DEPLOY.md`.

## Test
    uv run pytest
    uv run python docs/architecture/checks/check_docs.py
    uv run python docs/architecture/checks/check_schema.py <url of an empty database>
    uv run python scripts/eval_live.py [--url https://...]   # real model and sandbox
    uv run python scripts/eval_hard.py                        # real model

GitHub Actions runs the offline tests on every push, with no secrets; the private sample file is not in the
repository, so its tests are skipped there. `/healthz` shows the deployed commit.

## How AI was used
- **In the product:** one model call per message returns labels only (intent, day, slot, language). It writes no
  replies and decides nothing.
- **To build it:** an AI coding agent (Claude Code) wrote code, tests and documents and drove browser tests, under
  my instructions; I decided scope, approved pushes and deployed. It was also asked to audit its own work
  adversarially, and the findings were fixed. A native speaker reviewed the Tamil.

## Results
Each line is a separate run; do not add them up.

**25 December 2026** (app run locally, live sandbox and model unless said)
| Run | Result | Report |
|---|---|---|
| 37 conversations through the evaluation endpoints | 34 passed; 29 TMS writes verified | `docs/EVAL_LIVE.md` |
| Gold set, real model, simulated TMS (not held out) | Action 100% of 274, no wrong write | `docs/EVAL_AI.md` |
| Word list only, simulated TMS | Action 91.2%, no wrong write | `docs/EVAL_BACKUP.md` |
| Hard set, first score, simulated TMS | 54 of 60; 3 failures scored as wrong writes, one of them a scoring mismatch | `docs/EVAL_HARD_FIRST.md` |
| Hard set, backup model only, after fixes | 47 of 60; 2 wrong writes | `docs/EVAL_HARD_GROQ.md` |

On 26 December, on Gemini with a simulated TMS: **6 earlier failures retested: 5 pass**, 1 not run (the model timed out twice).
12 earlier passes retested: all pass. No wrong write. This is not a new score out of 60 (`docs/EVAL_HARD_RETEST.md`).

**26 December 2026** (the deployed app, real browser, live sandbox; 14 free-text messages)
| Test | Result |
|---|---|
| While the sandbox refused all writes (about 16:30 until between 16:52 and 17:01 IST) | Customers heard "noted, will confirm shortly", never "booked"; replies took about 70 s |
| Booking, address, payment and STOP saved during the outage | All arrived after it, each exactly once |
| New booking, address, online payment, return, STOP on a separate key | PASS, one change each in the TMS |
| Takeover, second operator refused, silence, hand back | PASS |
| Inbox filters, analytics counts, phone width, sign out | PASS |
| Worker contacting new failures after the fix (when two brands were set) | PASS: 50 new cases, those two brands only |
| Two-browser live test at 17:17 to 17:31, on the build of `c4bfd77`: booking, takeover, wrong pincode, discount then return, abuse, STOP, refresh and double click | Customer side: 14 steps passed, 1 failed (no desk contact details in the polite close). Screenshots `docs/evidence/e2e-*` |

**26 December 2026, evening** (deployed `8715d0e`, spare sandbox keys, TMS read after each; at most 9 AI calls)
| Test | Result |
|---|---|
| Booking, then "what time?" and "thanks" | PASS: one booking, one reply to "thanks", no question |
| New address in another city, then a day | PASS: city read back and saved; one booking |
| Address and "tomorrow evening" in one message | PASS: both done in order, each with its own yes |
| Opt-out without the word STOP; "stop wasting my time" | PASS: opted out then silence; the second was not opted out |
| Plain booking through the evaluation endpoint | PASS: in the TMS on the first read after the reply |
| Returned shipment | PASS: nothing booked |
| Desk "Check TMS again" on a normal case | PASS: refused, nothing changed |
| Brand filter; inbox and case page on a desktop | PASS; phone width was checked on a local build only |

**26 December 2026, night** (deployed `740ee6b`, confirmed by `/healthz`; spare sandbox key, TMS read after each; at most 4 AI calls)
| Test | Result |
|---|---|
| Evaluation endpoints: booking with a follow-up question | PASS: one booking; the follow-up restated it |
| Address change, online payment, return | PASS: one change each in the TMS, each only after a yes |
| STOP, then another message | PASS: opted out, then silence |
| Desk: take over, a customer message, hand back | PASS: the agent stayed silent while the desk held the case |
| Repository, linked documents and pictures, signed out | PASS |
| New failure with no desk page open and no calls from us (only the pinger) | PASS: created 22:25:00, messaged 22:32:09 IST, 7 minutes. One trial |

Offline, without any model: 674 tests pass; gold set 237 of 274 and hard set 31 of 60, with no wrong write.
Deployed code: commit `740ee6b`; later commits change documents only. Still tested offline only: the
last-24-hours-first order, the limit of 10 places for older failures, and "Release".

The expired-booking rule of `c4bfd77` is tested against a simulated TMS only. Also not tested live: a desk screen
showing an unanswered write, and an expired desk session.

## Limits
- **No real WhatsApp or SMS messages.** A web chat page only.
- **A booked rescue is not a confirmed delivery.** The TMS reports no delivery, so there are no delivery or RTO figures.
- **Some names and places can still reach the AI:** lower-case names ("give it to ramesh"), places with no clue word
  ("at whitefield"), and Hindi or Tamil locality names (`docs/architecture/05_AGENT.md`).
- **Hindi and Hinglish are not reviewed by a native speaker**, neither replies nor recognised words. Tamil was.
- **"Release" for a stuck TMS change is tested offline only.**
- Free AI: 15 requests a minute, 500 a day, frequent timeouts; a word list then handles simple replies.
- Free hosting sleeps. New NDRs are read while idle only if a pinger keeps the server awake; contact also needs a
  free place under 50 and a working TMS. Contact brings reminders, which wake the free database more often.
- Failures over a day old use at most 10 of the 50 places (`BACKLOG_MAX_CASES`), so an old backlog clears slowly.
  Silent cases still go to the desk: about 160 old ones a day, plus the new failures.
- A city is proposed from the pincode only for 11 large cities; otherwise the customer is asked.
- An unusual way of asking to stop can be missed. Reply STOP always works.
- While the TMS is failing, a confirmation can take about 70 s. An unsent write goes to the desk after 30 minutes.
- Signing out removes the browser's cookie; a copied cookie still works until it expires (12 hours).
- Angry customers are given one contact, a public email set in `DESK_CONTACT`; no one is paged.
- TMS limit of 30 calls a minute per key: in a burst, some bookings are confirmed later.
- One shared desk password. One instance only.
