# ADR 002: FastAPI, psycopg, React
**Context.** Replies wait on the LLM and TMS. The author must explain every line.
**Problem.** Choose one stack that can be built and explained in time.

| Option | Speed to build | Async I/O | Schemas | Verdict |
|---|---|---|---|---|
| FastAPI | High | Built in | Pydantic, OpenAPI | Chosen |
| Flask | High | Limited | Add-ons | Rejected: more parts to assemble |
| Node backend | Medium | Built in | Add-ons | Rejected: no gain over Python here |
| psycopg with plain SQL | High | Yes | | Chosen: guarantees are visible |
| SQLAlchemy | Medium | Yes | | Rejected: hides the guarded statements |
| React, static build | Medium | | TypeScript | Chosen: live inbox and chat |
| Server templates with HTMX | High | | | Fallback if the console is late |
| Vercel frontend | Medium | | | Rejected: second deploy and CORS |
| Supabase | Medium | | | Rejected: only its Postgres would be used |

**Decision.** FastAPI served by uvicorn, Pydantic, httpx, psycopg 3; React, TypeScript, Tailwind, TanStack Query; pytest.
**Advantages.** Few concepts and one deployment.
**Disadvantages.** Hand-written SQL; two languages in the repo.
**Consequences.** SQL lives only in `cases/store.py`, `tms/writer.py`, `worker.py` and `metrics.py`.
**Reconsider when** the console is not usable by Saturday noon: switch to HTMX.
