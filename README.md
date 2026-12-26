# Dellivery Rescue

Recovers failed deliveries (NDRs) by chat, in English, Hindi, Hinglish and Tamil. A pilot on the TMS sandbox:
it has a web chat page and sends nothing to phones. A booked rescue is not a confirmed delivery.

**Live link:** <https://dellivery-rescue.onrender.com> (desk at `/desk`; a sleeping free server takes about a minute to wake)

Discovery note: `docs/DISCOVERY.md`. Note to the client: `NOTE.md`.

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
| Two-browser run at 17:17 to 17:31, on the build of `c4bfd77`: booking, takeover, wrong pincode, discount then return, abuse, STOP, refresh and double click | Customer side: 14 steps passed, 1 failed (no desk contact details in the polite close). Screenshots `docs/evidence/e2e-*` |

The expired-booking rule of `c4bfd77` is tested against a simulated TMS only. Also not tested live: a desk screen
showing an unanswered write, and an expired desk session.

## Limits
- No WhatsApp or SMS. No delivery status from the TMS, so no delivery or RTO figures.
- Free hosting sleeps: new NDRs wait until someone uses the app or the webhook calls.
- Free model tiers: 15 requests a minute, frequent timeouts.
- While the TMS is failing, a confirmation can take about 70 s to answer.
- A write still unsent after 30 minutes goes to the desk; it is not retried after that.
- Signing out removes the browser's cookie; a copied cookie still works until it expires (12 hours).
- An English address request can be answered in the NDR's language.
- The desk contact given to angry customers is a name only (`DESK_CONTACT`), with no number or email.
- The case page can show the earlier TMS status for up to a minute after a confirmed write.
- Removing personal details before the model call is not complete (see `docs/architecture/05_AGENT.md`).
- TMS limit of 30 calls a minute per key: in a burst, some bookings are confirmed to the customer later.
- One shared desk password. One instance only. A native speaker reviewed the Tamil replies on 26 December 2026 and changed nothing. Hindi and Hinglish have not been reviewed by a native speaker, and neither have the words the app recognises by itself.
- Failed writes were seen live once, during the outage of 26 December.
