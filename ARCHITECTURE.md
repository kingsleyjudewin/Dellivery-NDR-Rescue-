# Architecture

One Python web service, one PostgreSQL database, one AI call per message that only labels what the customer meant.
Longer design notes are in `docs/architecture/`; this file describes the code as it is.

## Colour key
Colour shows who does the work, here and in [docs/architecture/DIAGRAMS.md](docs/architecture/DIAGRAMS.md).

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 260}}}%%
flowchart TB
  k1(Customer):::cust ~~~ k5(Desk person):::desk
  k2(AI model):::ai ~~~ k6[(Database)]:::db
  k3(Fixed code):::code ~~~ k7(Problem or retry):::bad
  k4(Dellivery TMS):::tms
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef ai fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
  classDef bad fill:#FEE2E2,stroke:#DC2626,stroke-width:2px,color:#0F172A
```

## One web app does the work; the AI only reads messages
Read from left to right: who calls the app, what runs inside it, and what it depends on.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 18, "rankSpacing": 36, "wrappingWidth": 260}}}%%
flowchart LR
  subgraph who[People and callers]
    C(Customer chat):::cust
    E(Evaluator):::cust
    D(Desk console):::desk
    P(cron-job.org):::code
  end
  subgraph app[FastAPI app on Render]
    API(Web routes<br/>app/api):::code
    W(Timed worker<br/>app/worker.py):::code
    S(Cases and rules<br/>app/cases/service.py):::code
    WR(TMS writer<br/>app/tms/writer.py):::code
  end
  subgraph ai[Reads masked text]
    direction TB
    G(Gemini):::ai -- fails --> Q(Groq):::ai
    Q -- fails --> L(Local word list):::code
  end
  DB[(Neon Postgres)]:::db
  T(Dellivery TMS):::tms
  C --> API
  E --> API
  D --> API
  P -- ping --> API
  API --> S
  W --> S
  S --> ai
  S --> DB
  S --> WR
  WR --> T
  style who fill:none,stroke:#64748B
  style app fill:none,stroke:#64748B
  style ai fill:none,stroke:#64748B
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef ai fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
```

The TMS can also send a webhook. It has no signature, so it is only a hint: the app asks the TMS what is true
(`app/api/hooks.py`).

## The AI labels, fixed code decides
Read from the top: a message is checked for STOP and ownership before anything tries to understand it.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 260}}}%%
flowchart TB
  A(Customer message saved):::cust --> B{Says STOP?}:::code
  B -- yes --> X(Opt out, confirm once):::code
  B -- no --> C{Who has it?}:::code
  C -- operator or opted out --> Y(Agent stays silent):::desk
  C -- desk queue --> Z(Say once: team will help):::desk
  C -- agent --> D(Privacy gate<br/>app/agent/privacy.py):::code
  D --> E{Needs AI?}:::code
  E -- yes, masked --> F(AI labels the meaning<br/>Gemini, Groq, word list):::ai
  E -- no, read here --> G(Rules decide next step<br/>app/agent/rules.py):::code
  F --> G
  G --> H{Customer said yes?}:::code
  H -- no --> I(Ask or repeat back):::code
  H -- yes --> J(Act on it, below):::tms
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef ai fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
```

A case that is at the desk only because the customer was silent goes back to the agent when they reply.

## Nothing is sent before it is saved
This carries on from a "yes" above: follow the TMS answer to see what the customer is told.
Before a booking, address or payment change is sent, the shipment is read: one being returned is not changed.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 260}}}%%
flowchart TB
  A(Customer said yes):::cust --> B[(Save the write first)]:::db
  B --> C(Send with a fixed key<br/>app/tms/writer.py):::tms
  C --> D{TMS answer?}:::code
  D -- accepted --> E(Tell the customer):::code
  E --> F(Worker reads it back):::code
  F --> G{Change visible?}:::code
  G -- yes --> H[(Marked verified)]:::db
  G -- no --> R(Desk reviews it):::desk
  D -- no answer --> U(Say: not confirmed yet):::bad
  U --> V(Worker retries, same key):::bad
  V -- accepted later --> E
  D -- refused --> N{Can customer fix it?}:::code
  N -- yes --> O(Ask again):::code
  N -- no --> R
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
  classDef bad fill:#FEE2E2,stroke:#DC2626,stroke-width:2px,color:#0F172A
```

## A lost answer does not book twice
Read downwards in number order; the shaded part is the failure.

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "actorMargin": 20, "width": 110, "boxMargin": 6}}}%%
sequenceDiagram
  autonumber
  box rgba(37,99,235,0.15) Customer
    participant C as Customer
  end
  box rgba(22,163,74,0.15) Our code
    participant A as TMS writer
  end
  box rgba(71,85,105,0.18) Database
    participant D as Postgres
  end
  box rgba(234,88,12,0.15) Dellivery
    participant T as TMS
  end
  C->>A: Yes
  A->>D: Save booking and key
  A->>D: Mark unknown before sending
  A->>T: Book, key K
  rect rgba(220,38,38,0.15)
    Note over T: Booking made
    T--xA: Answer lost
    Note over A: Wait a moment
    A->>T: Same request, key K
    Note over T: K seen: still one booking
  end
  T-->>A: Accepted
  A->>D: Mark acknowledged
  A->>C: Booked
  A->>T: Worker reads the shipment
  T-->>A: One booking
  A->>D: Mark verified
```

## Eight tables, with the case at the centre
Each line reads "one to many" from the single bar to the crow's foot; only key columns are shown.

```mermaid
erDiagram
  tenants ||--o{ ndrs : "has"
  ndrs ||--o{ cases : "recovered by"
  cases |o--o| cases : "follows"
  cases ||--o{ messages : "holds"
  cases ||--o{ tms_writes : "sends"
  cases ||--o{ events : "logs"
  cases |o--o{ llm_calls : "costs"
  tenants {
    text id PK
    text label
  }
  ndrs {
    text tenant_id PK
    text ndr_id PK
    text awb
    text reason_code
    bytea pii_enc
  }
  cases {
    uuid id PK
    text ndr_id FK
    uuid previous_case_id FK
    text stage
    text owner
  }
  messages {
    bigint id PK
    uuid case_id FK
    text sender
    text body
  }
  tms_writes {
    uuid id PK
    uuid case_id FK
    text action
    text idempotency_key UK
    text status
  }
  events {
    bigint id PK
    uuid case_id FK
    text type
    text actor
  }
  llm_calls {
    bigint id PK
    uuid case_id FK
    text masked_input
    int latency_ms
  }
  opt_outs {
    text tenant_id PK
    text phone_hash PK
  }
```

`opt_outs` has no foreign key on purpose, so that a STOP outlives every other record.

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
6. On a yes, `tms/writer` saves the write and sends it. The customer is told once the TMS accepts, and the worker
   then reads the shipment back. (With no worker running, the read-back comes first.)
7. `cases/store` changes the stage and records the event.

The worker reads open failures every 20 minutes (all pages, 50 per page), contacts new ones, retries writes, sends
one reminder after 45 minutes and hands a silent case to the desk after 90. Known ids are held in memory, so a read
that finds nothing new costs no database query. The rate limiter keeps places for customers' writes.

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

## Browser voice call (not a phone call)
It is off unless switched on. The desk can ring the customer's open chat page, or the customer can click
**Talk by voice** there. It runs through Sarvam: one call per order, 3 minutes, 5 a day for all orders together.
A turn still working after 12 seconds says it is noted and finishes in the background.
Our rules answer each turn, as in the chat, and a booking still needs a clear yes. The
words used are the ones Sarvam's speech-to-text reports to the chat page; the voice agent's own account of them is only
compared, and a disagreement or nothing heard means it asks again. Address cases are never called.
If two turns in a row cannot be used, it points to the chat and ends the call. On a call, "stop calling me" (English
only) is answered with "Should we stop contacting you?", and only a yes opts out.

- **What Sarvam receives:** the customer's voice and whatever they say, the replies spoken to them, a random id and a
  short-lived call reference. Our replies are checked first, so we send no name, address, phone number or AWB.
- **Recordings:** Sarvam keeps call data for its workspace retention period. We found no switch that turns recording
  off. Sarvam's documents say data is kept indefinitely until a workspace owner sets a period, and that zero retention
  is not offered for voice agents. Anything a customer says aloud is covered, even if they were asked to type it.
- Set `VOICE_ENABLED` and the values listed with it in `.env.example`.

## Known limits
- **No real WhatsApp or SMS messages.** A web chat page only.
- **A booked rescue is not a confirmed delivery.** The TMS reports no delivery, so there are no delivery or RTO figures.
- **Some names and places can still reach the AI:** those with no clue word ("ramesh will take it") and some Hindi or
  Tamil locality names. Masking works by patterns (`docs/architecture/05_AGENT.md`).
- **Hindi and Hinglish are not reviewed by a native speaker**, neither replies nor recognised words. Tamil was,
  on 26 and 27 December.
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
- One shared desk password, and one public reviewer login. No per-person accounts. One instance only.
- Anyone using the public reviewer login can write as a case's customer or as its desk, which can change that
  sandbox shipment, and can close a case. The chat link lasts 12 hours.
- After a customer books, the desk's Shipment card can show the earlier TMS status for up to a minute.
- The chat page's limit of 20 messages is per order and resets when the server restarts. Many orders together can
  still use up the free AI's 500 requests a day; the evaluation endpoints are not limited this way.
- Voice: 5 calls a day in total. Anyone with a chat link can use one of them. "Right" is not yet counted as a yes.
