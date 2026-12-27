# Architecture

## What it does
The app recovers failed deliveries for Dellivery by chat, in English, Hindi, Hinglish and Tamil. It asks the customer what they want, repeats it back, and waits for a yes.
Only then does code write one change to the Dellivery TMS; the desk can watch and take over.

## System design
```mermaid
%%{init: {"flowchart": {"nodeSpacing": 14, "rankSpacing": 70, "wrappingWidth": 150}}}%%
flowchart TB
  subgraph people[People]
    C(Customer<br/>chat page):::people & D(NDR desk<br/>console):::people & E(Evaluator<br/>eval endpoints):::people
  end
  subgraph app[App on Render]
    API(Web routes<br/>app/api):::code & W(Worker<br/>worker.py):::code & S(Cases<br/>app/cases):::code
    A(Privacy, rules<br/>app/agent):::code & L(Word list<br/>backup.py):::code & WR(TMS client<br/>app/tms):::code
  end
  subgraph data[Data]
    DB[(Neon<br/>Postgres)]:::db
  end
  subgraph out[Outside services]
    SV(Sarvam<br/>voice):::ai & P(cron-job.org):::host & T(Dellivery<br/>TMS):::tms
    G(Gemini):::ai & Q(Groq):::ai
  end
  C -- text, words heard --> API
  D -- desk actions --> API
  E -- AWB and key --> API
  C <-- speech --> SV
  SV -- turn: what to say? --> API
  P -- ping --> API
  API -- text --> S
  W -- new cases --> S
  W -- reads, retries --> WR
  S -- text --> A
  S -- masked text --> G
  S -- if Gemini fails --> Q
  S -- if both fail --> L
  S -- confirmed change --> WR
  S -- cases --> DB
  WR -- saved writes --> DB
  WR -- booking + key --> T
  T -- shipments --> WR
  classDef people fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef ai fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
  classDef host fill:#FEF9C3,stroke:#CA8A04,stroke-width:2px,color:#0F172A
```
Colours: blue people, green our code, purple AI and speech, orange Dellivery TMS, grey database, yellow ping.

The brief's path: failed deliveries from the TMS -> agent -> customer chat -> TMS update -> desk console.

- The worker reads open failures every 20 minutes, reminds once after 45 minutes and hands to the desk after 90.
- The desk takes over in `app/cases/desk.py`; the agent then stays silent. Evaluation calls (`app/api/eval.py`) use the chat's handler.

**Browser voice call** (not a phone call; off unless `VOICE_ENABLED`; `web/src/Call.tsx`, `app/api/voice.py`, `app/voice/`):
- The desk rings the open chat page, or the customer clicks **Talk by voice**. 5 a day, 1 per order, 3 minutes.
- Sarvam cannot book: it asks `/api/voice/turn` what to say. The same rules and writer as chat decide, after a yes.
- The app uses the words the chat page heard. Sarvam's own account is only compared. Slow turns finish in chat.

## How it behaves
### One customer message
```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 35, "wrappingWidth": 190}}}%%
flowchart TB
  M(Message saved):::people --> ST{Clear STOP?}:::code
  ST -- yes --> X(Opt out, confirm once):::code
  ST -- no --> O{Agent's case?}:::code
  O -- operator or opted out --> SIL(Stay silent):::code
  O -- desk queue --> ONCE(Say once: team will help):::code
  O -- yes --> PG{Privacy gate:<br/>read here?}:::code
  PG -- no, mask it --> G(Gemini):::ai
  G -- fails --> Q(Groq, if key set):::ai
  Q -- fails --> L(Word list):::code
  PG -- yes --> R(Rules):::code
  G & Q & L --> R
  R -- not clear, or detail missing --> ASK(Ask again):::code
  R -- unclear twice, person, fraud --> DESK(Desk queue):::people
  R -- change complete --> Y{Customer says yes?}:::people
  Y -- no --> ASK
  Y -- yes --> SV(Save the write, send it):::code
  SV --> A{TMS answer?}:::tms
  A -- accepted --> OK(Say booked):::code
  A -- none yet --> WAIT(Say: will confirm):::code
  A -- refused, fixable --> ASK
  A -- refused, other --> DESK
  classDef people fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef ai fill:#EDE9FE,stroke:#7C3AED,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
```
`app/cases/service.py` runs these steps, one message at a time for each case.
The AI returns labels only; `app/agent/rules.py` decides, within `config/brands.yaml`.
A booking is today to 3 days ahead, never Sunday, in an unstarted slot. A shipment being returned takes no change.

### A lost TMS response
```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 35, "wrappingWidth": 200}}}%%
flowchart TB
  A[(Save the write and its key)]:::db --> B[(Mark it unknown)]:::db --> C(Send):::code --> D{Answer?}:::tms
  D -- none --> E(Send the same bytes,<br/>same key):::code --> D
  D -- accepted --> F(TMS holds one booking):::tms --> H(Read the shipment back):::code
  H -- shows it --> V[(Verified)]:::db
  H -- does not --> R(Desk reviews):::people
  D -- still none after 30 minutes --> R
  classDef people fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
```
The key is a SHA-256 of tenant, delivery, action, body and confirmation number; every retry sends the same key and body.
The write is committed as `unknown` before it is sent, so a crash reads as "maybe sent", and the worker finishes it.
On a 429, nothing more goes out on that key until the TMS's `Retry-After` time has passed (`app/tms/limiter.py`).
The customer hears "booked" only after the TMS accepts, and a refusal on a retry means reading the shipment first. `tests/test_writer.py` loses 100 responses and gets 100 single bookings.

## Data model
```mermaid
erDiagram
  tenants ||--o{ ndrs : has
  ndrs ||--o{ cases : "recovered by"
  cases |o--o| cases : follows
  cases ||--o{ messages : holds
  cases ||--o{ tms_writes : sends
  cases ||--o{ events : logs
  cases |o--o{ llm_calls : costs
  tenants {
    text id PK
  }
  ndrs {
    text ndr_id PK
  }
  cases {
    uuid id PK
  }
  messages {
    bigint id PK
  }
  tms_writes {
    uuid id PK
  }
  events {
    bigint id PK
  }
  llm_calls {
    bigint id PK
  }
  opt_outs {
    text phone_hash PK
  }
```
| Table | Stores | Rule the database enforces |
|---|---|---|
| `tenants` | One TMS key: the desk's, or an evaluator's | Data is separate per key |
| `ndrs` | A failed delivery as the TMS reported it | A repeated event is one row |
| `cases` | The conversation: stage, owner, draft, outcome | One open case per failed delivery |
| `messages` | Customer, agent and operator messages | One per chat page message id |
| `tms_writes` | Each change to send, with body and key | One live re-attempt per delivery |
| `events` | The timeline | Rows cannot be updated |
| `opt_outs` | Who said STOP | No foreign key, so it outlives other rows |
| `llm_calls` | Masked input, tokens, time, error | Tied to its case |

- Source: `docs/architecture/schema.sql`. All SQL that moves a case is in `app/cases/store.py`.
- Encrypted: evaluator TMS keys, and each delivery's name, phone and house line. Hashed: key ids and phone numbers.
- Not encrypted: message text, city, pincode, and an address being collected or sent.
- After 30 days the worker deletes personal details, message text, address bodies and AI call rows.
  An evaluator's key is removed 7 days after its last use. Events and opt-outs are kept.

### Case stages
| Stage | Meaning | What can come next |
|---|---|---|
| `new` | Created; no question sent yet | `awaiting_customer`, `awaiting_confirmation`, `closed` |
| `awaiting_customer` | A question is waiting for an answer | `awaiting_customer`, `awaiting_confirmation`, `closed` |
| `awaiting_confirmation` | A change is repeated back and waits for a yes | `executing`, `awaiting_customer`, `awaiting_confirmation`, `closed` |
| `executing` | A confirmed change is going to the TMS | `awaiting_customer`, `closed` |
| `closed` | Finished, with an outcome | nothing |

Write statuses: `pending`, `unknown`, `acknowledged`, `verified`, `rejected`, `manual_review`.

## Trade-offs
| Choice | Why | What it costs us |
|---|---|---|
| One app, worker inside it | One deploy; one person built it | Cannot run two copies |
| Approved replies, not AI-written | Cannot promise or invent anything | Stiff answers to odd questions |
| AI labels, never decides | Rules can be tested | New behaviour needs code |
| A yes before every change | A misread does no harm | One more message each time |
| Postgres as the work list, no queue | Survives restarts; no extra service | A loop polls the database |
| Address read by our own parser | Addresses stay away from the AI | More follow-up questions |
| Free hosting and free AI tier | No running cost | Sleeps without a ping; AI timeouts and daily limit |
| Browser voice, not phone calls | The voice provider could not issue a number during the build | The customer must have the chat page open |

## Known limits
- No real WhatsApp or SMS. Nothing reaches a phone.
- A booked rescue is not a confirmed delivery. The TMS reports none, so there are no delivery or RTO figures.
- Some names and places can still reach the AI, mainly without a clue word. Masking works by patterns.
- Hindi and Hinglish wording is not checked by a native speaker. Tamil was, on 26 and 27 December.
- No real staff accounts: one desk password and one public reviewer login.
- One running copy of the app. Rate limiters and call words are held in memory.
- No database migrations: the schema is applied only to an empty database.
- "Release" of a stuck TMS change is tested offline only.
- Free AI: 15 requests a minute, 500 a day, frequent timeouts.
- Free hosting sleeps. New failures are read only while a ping keeps it awake.
- Contact needs a free place under 50 and a working TMS. Reminders also wake the free database.
- Failures over a day old get at most 10 of the 50 places, so an old backlog clears slowly.
- Silent cases still go to the desk: about 160 old ones a day (an estimate), plus new ones.
- A city is proposed from the pincode only for 11 large cities. Otherwise the customer is asked.
- An unusual way of asking to stop can be missed. Replying STOP always works.
- While the TMS fails, a confirmation can take about 70 seconds. An unsettled write goes to the desk after 30 minutes.
- The TMS allows 30 calls a minute per key, so bursts are confirmed later.
- Purging old data happens only while the worker runs.
- A chat link from the desk login never expires; one from the reviewer login lasts 12 hours.
- Signing out removes the cookie. A copied cookie works until it expires, after 12 hours.
- The TMS webhook is not signed. It only makes the app ask the TMS.
- Angry customers are given one public email (`DESK_CONTACT`). Nobody is paged.
- Anyone with the public reviewer login can write as customer or desk, change that sandbox shipment, and close a case.
- After a booking, the desk's Shipment card can show the earlier TMS status for up to a minute.
- The chat page takes 20 messages per order in 10 minutes. The limit resets on restart; many orders can still use up the AI quota.
- The evaluation endpoints have no per-order message limit.
- Voice: 5 calls a day for everyone together. Anyone with a chat link can use one.
- Voice: Sarvam receives the customer's speech, our spoken replies, a random id and a short-lived call reference.
  Replies are checked first, so we send no name, address, phone number or AWB.
- Voice: Sarvam keeps call data for its retention period. We found no switch to stop recording; its documents say
  data is kept until a workspace owner sets a period, and zero retention is not offered for voice agents.
  Anything a customer says aloud is covered.
- Voice: addresses are typed, not spoken. Address cases are never called.
- Voice: after two turns that cannot be used, the call points to the chat and ends.
- Voice: "stop calling me" works in English only, and needs a yes.
- Voice: "Right" is not understood as yes.
- Voice on the live app is tested with one Tamil call. English, and silence then hang-up, are not.
