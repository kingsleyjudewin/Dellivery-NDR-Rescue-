# Diagrams

The system overview, one message's journey, the lost-response sequence and the data model are in
[ARCHITECTURE.md](../../ARCHITECTURE.md). These cover the rules. Names match the code.

## Colour key
Colour shows who does the work.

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

## 5. A case has five stages, and closed is final
Read from the top; each arrow says who or what moves the case. These are all the moves `app/cases/store.py` allows.
"Ended" means STOP, abuse, a newer case or the desk closing it.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 70, "rankSpacing": 70, "wrappingWidth": 260}}}%%
flowchart TB
  new -->|opening sent| awaiting_customer
  awaiting_customer -->|details complete| awaiting_confirmation
  awaiting_confirmation -->|says yes| executing
  executing -->|TMS accepts, or ended| closed
  awaiting_customer -->|detail missing| awaiting_customer
  awaiting_confirmation -->|changed| awaiting_confirmation
  awaiting_confirmation -->|no, hand back| awaiting_customer
  executing -->|refused, hand back| awaiting_customer
  awaiting_customer -->|ended early| closed
  awaiting_confirmation -->|ended early| closed
  new -->|linked case| awaiting_confirmation
  new -->|opted out| closed
  new(new):::code
  awaiting_customer(awaiting_customer):::cust
  awaiting_confirmation(awaiting_confirmation):::cust
  executing(executing):::tms
  closed(closed):::db
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
```

A later request on a closed case starts a new, linked case. A follow-up for the desk starts at
`awaiting_customer`.

## 6. The failure reason picks only the first question
Read each row from the courier's reason to what the customer is asked. An unknown reason goes to the desk.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 260}}}%%
flowchart LR
  r1(CUSTOMER_NOT_REACHABLE):::tms --> q1(Which day and time?):::code
  r2(FUTURE_DELIVERY_REQUESTED):::tms --> q1
  r3(ADDRESS_ISSUE):::tms --> q2(Send the full address):::code
  r4(CUSTOMER_REFUSED):::tms --> q3(Keep it or return?):::code
  r5(COD_NOT_READY):::tms --> q4(Pay online or later?):::code
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
```

## 6, continued. Every change is checked, then needs a yes
The customer may ask for any change, whatever the reason: follow their answer downwards.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 18, "wrappingWidth": 260}}}%%
flowchart TB
  A{What do they want?}:::code
  A -- new day --> B(Day and time slot<br/>next 3 days, no Sunday):::code
  A -- new address --> C(Line, landmark, pincode<br/>TMS checks the pincode):::code
  A -- pay or return --> E(No extra details):::code
  B --> Y{Yes, and still valid?}:::cust
  C --> Y
  E --> Y
  Y -- yes --> T(TMS action<br/>reattempt, address, payment, return):::tms
  A -- a person --> H(Desk takes the case):::desk
  B -- outside dates twice --> H
  C -- pincode refused twice --> H
  T -- refused or unclear --> H
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
```

The desk also takes over for suspected fraud or a failed payment, after two unclear messages, a change the brand does not allow, or when the TMS cannot be
reached. A shipment already being returned takes no other change.

## 7. New failures are contacted without anyone asking
Read from the top: from the TMS to the customer, and to the desk if nobody answers.

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 260}}}%%
flowchart TB
  A(Read open failures<br/>every 20 minutes):::tms --> B[(Save the new ones)]:::db
  B --> C{Under 50 open?}:::code
  C -- no --> W(Wait for a place):::code
  C -- yes --> D{Failed within 24 hours?}:::code
  D -- yes --> E(Contact these first):::code
  D -- no --> F(At most 10 places):::code
  E --> G(Opening message and question):::code
  F --> G
  G --> H{Reply in 45 minutes?}:::cust
  H -- yes --> K(Carry on the chat):::cust
  H -- no --> I(One reminder):::code
  I --> J{Reply in 45 more?}:::cust
  J -- yes --> K
  J -- no --> L(Desk queue):::desk
  classDef cust fill:#DBEAFE,stroke:#2563EB,stroke-width:2px,color:#0F172A
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
```

Nothing is sent before one full pass of the open failures, or during quiet hours if they are set. A TMS webhook
may save a failure sooner. A late reply to a silent case brings it back to the agent.

## 8. A change is not done until the TMS shows it
Read from `pending`; these are the statuses in `tms_writes`. A retry leaves a write `unknown`.

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 70, "rankSpacing": 70, "wrappingWidth": 260}}}%%
flowchart TB
  pending -->|about to send| unknown
  unknown -->|accepted| acknowledged
  acknowledged -->|read shows it| verified
  unknown -->|read shows it| verified
  unknown -->|refused| rejected
  unknown -->|cannot tell| manual_review
  acknowledged -->|reads disagree| manual_review
  manual_review -->|desk finds it| verified
  manual_review -->|desk releases| rejected
  pending -->|order returned| rejected
  pending -->|too late| manual_review
  unknown -->|rate limited| pending
  pending(pending):::code
  unknown(unknown):::bad
  acknowledged(acknowledged):::tms
  verified(verified):::db
  rejected(rejected):::bad
  manual_review(manual_review):::desk
  classDef code fill:#DCFCE7,stroke:#16A34A,stroke-width:2px,color:#0F172A
  classDef tms fill:#FFEDD5,stroke:#EA580C,stroke-width:2px,color:#0F172A
  classDef desk fill:#FCE7F3,stroke:#DB2777,stroke-width:2px,color:#0F172A
  classDef db fill:#E2E8F0,stroke:#475569,stroke-width:2px,color:#0F172A
  classDef bad fill:#FEE2E2,stroke:#DC2626,stroke-width:2px,color:#0F172A
```
