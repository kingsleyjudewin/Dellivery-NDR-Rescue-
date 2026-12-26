# Architecture

One Python web service, one PostgreSQL database, one AI call per message that only labels what the customer meant.
Longer design notes are in `docs/architecture/`; this file describes the code as it is.

## Diagram
```mermaid
flowchart LR
  C[Customer: web chat page] --> API
  E[Evaluation endpoints] --> API
  O[Desk console: React] --> API
  H[TMS webhook, a hint only] --> API
  P[Free pinger: GET /ping] --> API
  subgraph APP[One web instance: FastAPI]
    API[app/api] --> SVC[cases/service]
    W[worker: scan, retry, remind, hand off, purge] --> SVC
    SVC --> GATE[agent/privacy: mask, or read locally]
    GATE -->|masked text| U[agent/understand]
    SVC --> RULES[agent/rules and dates: decide]
    SVC --> REP[agent/replies: approved wording]
    SVC --> STORE[cases/store]
    SVC --> WR[tms/writer: save, send, read back]
    WR --> CL[tms/client: retries, limiter]
    API --> DESK[cases/desk and metrics]
  end
  U -->|labels only| AI[Gemini, then Groq; else a word list]
  STORE --> DB[(PostgreSQL)]
  WR --> DB
  CL --> TMS[Dellivery TMS]
```

## Data model
Eight tables (`docs/architecture/schema.sql` is the source of truth).

| Table | One row is | What it guarantees |
|---|---|---|
| `tenants` | One TMS key (hashed; the key itself encrypted) | Each key has its own data and rate limit |
| `ndrs` | A failed delivery as the TMS last reported it | A repeated event is one row; name, phone and address encrypted |
| `cases` | The recovery and its conversation: stage, owner, draft, outcome | At most one open case per failed delivery |
| `messages` | A customer, agent or operator message | A double submit from the chat page counts once |
| `tms_writes` | A change to send, with its exact body and key | One live re-attempt per failed delivery, by unique index |
| `events` | One step of the timeline | Append-only (a trigger refuses updates) |
| `opt_outs` | A phone (hashed) that said STOP | Outlives every other record |
| `llm_calls` | One AI call: masked input, tokens, time, error | The cost and privacy record |

## The path of one message
1. `app/api` accepts it and `cases/service` saves it. A clear STOP is obeyed at once, without waiting.
2. A short lease stops two messages of one case running together.
3. `agent/privacy` either reads it locally (yes, no, STOP, addresses) or masks it for the AI.
4. The AI returns labels: intent, day, slot, language. It writes no reply. If Gemini fails, Groq; if that fails, a
   word list.
5. `agent/rules` decides (within the brand's tone, actions and languages in `config/brands.yaml`): ask, restate for a yes, write, hand to the desk or close. Dates are computed in code
   (today to 3 days ahead, never Sunday); a pincode is checked with the TMS before an address is confirmed.
6. On a yes, `tms/writer` saves the write, sends it and reads the shipment back. Only then is the customer told.
7. `cases/store` changes the stage and records the event.

The worker reads open failures every 20 minutes (all pages, 50 per page), contacts new ones, retries writes, sends
one reminder after 45 minutes and hands a silent case to the desk after 90.

## A lost TMS response
1. The write is stored first, with a key derived from tenant, delivery, action, body and confirmation number.
2. It is marked `unknown` **before** it is sent, so a crash looks like "maybe sent", never "not sent".
3. No answer: the same bytes are sent again with the same key, with backoff. A `Retry-After` is obeyed.
4. A refusal on a retry proves nothing about the first try, so the shipment is read: the change is there
   (`verified`) or the desk decides (`manual_review`).
5. Not settled in 30 minutes: the desk. The customer is told it will be confirmed, never that it is booked.

Tests: 100 lost responses give 100 single bookings, with and without the TMS honouring keys
(`tests/test_writer.py`).

## Trade-offs and what they cost
| Choice | Why | Cost |
|---|---|---|
| AI labels only; replies are approved wording | It cannot promise or invent anything | Stiff replies; odd questions get a standard answer |
| Fixed rules decide, not the AI | Testable, explainable | New behaviour needs code |
| Addresses parsed locally | Addresses stay out of AI logs | The parser is simpler than a model; more follow-up questions |
| Masking by patterns and clue words | No second model, no cost | It can miss a name or place |
| Every change needs a yes | A misread does no harm | One more message per case |
| One instance, limiter in memory | Simple, ₹0 | Cannot run two copies |
| Postgres as the work list, no queue service | Survives restarts | A loop polls; more database time |
| Free hosting and AI tiers | ₹0 | Sleeps without a pinger; AI timeouts; 500 AI calls a day |
| Web chat instead of WhatsApp | ₹0, testable | Reaches no phone |
| 50 open cases per desk key | Desk and TMS limits | A large backlog clears slowly |
| Shared desk password, limited reviewer login | Enough for a pilot | No per-person accounts |
