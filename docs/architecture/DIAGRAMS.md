# Diagrams

Rendered by GitHub. Names match the modules in 02 and the statuses in 06 and 07.

## 1. System context
```mermaid
flowchart LR
  C[Customer] <--> S[Dellivery Rescue]
  E[Evaluator] --> S
  O[NDR desk] <--> S
  S <--> T[Dellivery TMS]
  S -- masked text --> L[LLM provider]
```

## 2. Containers
```mermaid
flowchart TB
  subgraph App[One web instance]
    W[React console and chat page, static files]
    A[FastAPI routes]
    M[Case, agent and TMS modules]
    B[Background loop]
  end
  W --> A --> M
  B --> M
  M --> D[(PostgreSQL)]
  M --> T[TMS]
  M --> L[LLM provider]
```

## 3. Module dependencies
```mermaid
flowchart TB
  api[api: eval, chat, desk, hooks] --> service[cases/service]
  worker --> service
  service --> privacy[agent/privacy]
  service --> understand[agent/understand]
  service --> rules[agent/rules]
  service --> replies[agent/replies]
  service --> client[tms/client]
  service --> writer[tms/writer]
  service --> store[cases/store]
  privacy --> address[agent/address]
  rules --> dates[agent/dates]
  writer --> client
  writer --> verify[tms/verify]
  client --> limiter[tms/limiter]
  store --> db[(db)]
  writer --> db
  api --> metrics
  metrics --> db
```

## 4. Understanding a message
```mermaid
sequenceDiagram
  participant S as cases/service
  participant P as privacy
  participant U as understand
  participant L as LLM
  participant R as rules
  S->>P: prepare(text, case)
  alt opt-out, yes or no, or address-like text
    P-->>S: local result
  else other text
    P-->>S: masked text
    S->>U: understand(masked)
    U->>L: prompt and schema
    L-->>U: JSON
    alt valid
      U-->>S: Understanding
    else invalid twice
      U-->>S: unclear
    end
  end
  S->>R: decide(understanding, context)
  R-->>S: reply, stage, draft, action
```

## 5. Recovery, normal path
```mermaid
sequenceDiagram
  participant C as Customer
  participant A as App
  participant D as Database
  participant T as TMS
  A->>C: Opening message and question
  C->>A: kal shaam ko bhej do
  A->>D: Save draft, awaiting_confirmation
  A->>C: Saturday 26 December, evening. Sahi hai?
  C->>A: Haan
  A->>D: Save write, executing
  A->>T: POST reattempt with key
  T-->>A: 2xx
  A->>T: GET shipment
  T-->>A: Change is present
  A->>D: verified, closed
  A->>C: Booked
```

## 6. NDR intake
```mermaid
sequenceDiagram
  participant H as Webhook
  participant W as worker
  participant T as TMS
  participant D as Database
  H->>W: Hint with AWB, may be dropped
  W->>T: GET ndr by AWB
  loop Every 20 minutes, page by page, even when idle
    W->>T: GET open NDRs
    T-->>W: 50 rows and next_page
  end
  W->>D: Insert, ignore if known
  alt New and not opted out
    W->>D: Create case, save opening message
  else Known or opted out
    W->>D: No contact
  end
```

## 7. Write status
```mermaid
stateDiagram-v2
  [*] --> pending: saved
  pending --> unknown: about to send
  unknown --> unknown: retry, same key
  unknown --> acknowledged: 2xx
  unknown --> verified: read shows change
  unknown --> rejected: 4xx on first attempt
  unknown --> manual_review: not settled in 30 min
  acknowledged --> verified: read shows change
  acknowledged --> manual_review: reads disagree
  verified --> [*]
  rejected --> [*]
  manual_review --> [*]: desk settles it
```

## 8. Lost response
```mermaid
sequenceDiagram
  participant A as tms/writer
  participant D as Database
  participant T as TMS
  A->>D: status unknown, attempt 1
  A->>T: POST reattempt, key K
  Note over T: Change is saved
  T--xA: Response lost
  A->>D: Event write_unknown
  Note over A: Wait with jitter
  A->>D: attempt 2
  A->>T: Same body, key K
  Note over T: Key K seen, no second booking
  T-->>A: 2xx
  A->>T: GET shipment
  T-->>A: One booking
  A->>D: verified
```

## 9. Human takeover during a reply
```mermaid
sequenceDiagram
  participant O as Operator
  participant A as App
  participant D as Database
  A->>D: Read case, version 4
  A->>A: LLM call in progress
  O->>D: Take over, version 5, owner human
  A->>D: Insert reply if owner is agent and version is 4
  D-->>A: No row inserted
  A->>A: Drop the reply
  O->>D: Manual reply
```

## 10. Conversation stages
```mermaid
stateDiagram-v2
  [*] --> new
  new --> awaiting_customer: opening sent, or desk follow-up
  new --> awaiting_confirmation: linked case, request complete
  new --> closed: opted out earlier
  awaiting_customer --> awaiting_customer: missing detail
  awaiting_customer --> awaiting_confirmation: details complete
  awaiting_customer --> closed: polite close or opt-out
  awaiting_confirmation --> awaiting_confirmation: changed request
  awaiting_confirmation --> awaiting_customer: no
  awaiting_confirmation --> executing: yes
  awaiting_confirmation --> closed: polite close or opt-out
  executing --> closed: accepted or opt-out
  executing --> awaiting_customer: rejected
  closed --> [*]
```

A later request on a closed case starts a linked case at `new`.

## 11. Deployment
```mermaid
flowchart LR
  G[GitHub repo] -- deploy --> R
  subgraph Render
    R[Free web instance, sleeps when unused]
  end
  K[Free pinger] -- GET /ping --> R
  P[(Free Postgres, Neon)]
  R --> P
  R --> T[TMS sandbox]
  R --> L[LLM]
  V[Secrets in host settings] --> R
```

## 12. What happens when a write fails
```mermaid
flowchart TB
  S[Send write] --> Q{Result}
  Q -- 2xx --> A[acknowledged, read back]
  Q -- 429 --> W[Wait for Retry-After] --> S
  Q -- 5xx, timeout --> K{Keys honoured?}
  K -- yes --> J[Wait with jitter, same key] --> S
  K -- no --> B[Read back only]
  Q -- 4xx --> F{First attempt?}
  F -- yes --> X[rejected, ask customer]
  F -- no --> B
  A --> M{Change visible?}
  B --> M
  M -- yes --> V[verified]
  M -- no, retries used --> H[manual_review, desk]
```
