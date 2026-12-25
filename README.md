# Dellivery Rescue

Recovers failed deliveries (NDRs). The design is in `docs/architecture/`; start with `00_EXECUTIVE_ARCHITECTURE.md`.

**Built so far (Phase 1):** foundation and pure decision logic. There is no TMS client, LLM client,
eval endpoint, worker or console yet, so the app cannot hold a conversation.

## Run
Needs Docker and [uv](https://docs.astral.sh/uv/) (uv fetches Python 3.12).

    docker compose up -d --wait
    cp .env.example .env
    uv run --env-file .env uvicorn app.main:app
    curl http://127.0.0.1:8000/healthz

## Test
    uv run pytest

Database tests use the compose database and create throwaway databases in it
(`TEST_DATABASE_URL` overrides the address). Some tests read the private gold file in
`tests/data/private/`; without it they are skipped and say so.

    uv run python docs/architecture/checks/check_docs.py
    uv run python docs/architecture/checks/check_schema.py <url of an empty database>
