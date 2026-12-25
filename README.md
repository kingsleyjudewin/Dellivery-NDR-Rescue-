# Dellivery Rescue

Recovers failed deliveries (NDRs) by chat, in English, Hindi, Hinglish and Tamil. A pilot on the TMS sandbox:
it has a web chat page and sends nothing to phones. A booked rescue is not a confirmed delivery.

**Live link:** _not deployed yet_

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
_Final test, hard-set and live results go here after the live run._

## Limits
- No WhatsApp or SMS. No delivery status from the TMS, so no delivery or RTO figures.
- Free hosting sleeps: new NDRs wait until someone uses the app or the webhook calls.
- Free model tiers: 15 requests a minute, frequent timeouts.
- Removing personal details before the model call is not complete (see `docs/architecture/05_AGENT.md`).
- TMS limit of 30 calls a minute per key: in a burst, some bookings are confirmed to the customer later.
- One shared desk password. One instance only. Hindi, Hinglish and Tamil unchecked by a native speaker.
- A failed TMS write was never seen on the sandbox; that path is tested only against a fake.
