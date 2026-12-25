# Dellivery Rescue

Recovers failed deliveries (NDRs). The design is in `docs/architecture/`; start with `00_EXECUTIVE_ARCHITECTURE.md`.

**Built so far (Phases 1 and 2):** decision logic, TMS client and write protocol, AI understanding, and the two
evaluation endpoints. Not built: the worker (reminders, retries after a request ends, purge), the desk API and
the console. Deploying: `docs/DEPLOY.md`.

## Run
Needs Docker and [uv](https://docs.astral.sh/uv/) (uv fetches Python 3.12).

    docker compose up -d --wait
    cp .env.example .env    # then fill in the empty values
    uv run --env-file .env uvicorn app.main:app
    curl http://127.0.0.1:8000/healthz

## Test
    uv run pytest

Database tests use the compose database and create throwaway databases in it
(`TEST_DATABASE_URL` overrides the address). Some tests read the private gold file in
`tests/data/private/`; without it they are skipped and say so.

    uv run python docs/architecture/checks/check_docs.py
    uv run python docs/architecture/checks/check_schema.py <url of an empty database>

## Measure
These call the real model, and `eval_live.py` also writes to sandbox NDRs it creates.

    uv run --env-file .env python scripts/eval_ai.py       # writes docs/EVAL_AI.md
    uv run python scripts/eval_live.py                     # writes docs/EVAL_LIVE.md
