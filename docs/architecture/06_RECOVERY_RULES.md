# 06 Recovery rules

Three independent fields describe a case: **stage** (where the conversation is), **owner** (who may reply) and the latest **write status** (07).

## Stages
| Stage | Meaning | Allowed next | Time limit |
|---|---|---|---|
| new | Known, not contacted | awaiting_customer, awaiting_confirmation, closed | Contact at once |
| awaiting_customer | A question is open | awaiting_customer, awaiting_confirmation, closed | Reminder at 45 min, desk at 90 min |
| awaiting_confirmation | Exact details repeated back | executing, awaiting_customer, awaiting_confirmation, closed | Same |
| executing | A write is in progress | closed, awaiting_customer (rejected) | Worker continues; desk after 30 min |
| closed | Outcome recorded | Nothing. It is history | None |

Anything else is refused by `store.advance(case_id, from_stage, to_stage, version)`, the only function that changes a stage. `new → awaiting_confirmation` is used by a linked case whose first message is already complete.

### Mapping from the requested 14 states
| Requested | Here |
|---|---|
| NDR_RECEIVED, CONTACT_PENDING | new |
| CONTACTED, AWAITING_CUSTOMER, COLLECTING_INFORMATION | awaiting_customer |
| VALIDATING_INFORMATION | A step inside one request; never stored |
| AWAITING_CONFIRMATION | awaiting_confirmation |
| WRITEBACK_PENDING, WRITEBACK_UNKNOWN | executing, with write status pending or unknown |
| ESCALATED | owner = human, any stage |
| RESOLVED, RTO_CONFIRMED, CUSTOMER_OPTED_OUT, CLOSED | closed, with an outcome |

## Ownership
- `agent`: automation may reply.
- `human` with no operator: waiting in the desk queue. Automation is silent.
- `human` with an operator: only that person may reply.

Sending to the desk is possible from every stage. Handing back returns to `awaiting_customer`. STOP works under both owners.

## Interface: `rules.decide(understanding, context)`
Pure: no database, network or clock. `now` comes from an injected clock and is part of the context.

| `DecisionContext` field | Holds |
|---|---|
| now | Timezone-aware time |
| stage, owner, outcome, reason_code | Workflow state |
| draft | The recovery draft: action, date, slot, line1, landmark, pincode |
| pending | What the customer is being asked to confirm: slot, address, prepaid, rto or nothing |
| address_check | unchecked, served or not_served, for the draft's pincode |
| shipment_check | unchecked, allows_change or blocks_change |
| unclear_count, pincode_refusals, outside_window_requests | Counters |

It returns the replies (template and parameters), the next stage, the new draft and at most one action:

| Action | Carried out by the caller | Then |
|---|---|---|
| check_pincode | `get_pincode` | Set `address_check`, call `decide` again |
| check_shipment | `get_shipment` | Set `shipment_check`, call `decide` again |
| write | The write protocol in 07 | |
| opt_out | The opt-out transaction below | |
| hand_off (reason) | Owner becomes human, with an audit event | |
| new_case | A linked recovery case | Call `decide` on it |

## Decision table
A closed case is handled first, under "Closed cases". Otherwise, checked from the top; the first matching row applies.

| # | Condition | Reply | Effect |
|---|---|---|---|
| 1 | opt_out | "We won't message you again" | Opt-out; close as opted_out |
| 2 | wants_human | Desk will help | Hand off: `asked_for_person` |
| 3 | reports_fraud | Desk will help | Hand off: `fraud` |
| 4 | payment_failed | Desk will help | Hand off: `payment_failed` |
| 5 | Stage executing | Still confirming; a new request goes to the desk | No second write |
| 6 | yes, stage awaiting_confirmation | None until the write settles | Recheck the date, then write the draft. If the slot is no longer valid, offer the next one and stay |
| 7 | no, stage awaiting_confirmation | Ask what to change | Keep the draft; nothing is pending |
| 8 | yes or no with nothing to confirm | "Sorry, I didn't understand" and the open question | As unclear (row 19) |
| 9 | reschedule with a day and slot, after the draft patch | Repeat back with a real date | awaiting_confirmation |
| 10 | reschedule still missing day or slot | Ask only for the missing part | awaiting_customer |
| 11 | fix_address: address complete, pincode unchecked | None yet | check_pincode |
| 12 | fix_address: address complete, pincode served | Repeat the address back | awaiting_confirmation |
| 13 | fix_address: address incomplete, or pincode wrong or not served | Ask only for that part | awaiting_customer. Second unserved pincode: desk |
| 14 | pay_online | "Switch this order to online payment?" | awaiting_confirmation |
| 15 | deny_order | "Someone at home may have ordered it. Shall we return it?" | awaiting_confirmation, draft rto |
| 16 | refuse | "Shall we return this order?" | awaiting_confirmation, draft rto |
| 17 | wants_offer | Cannot offer that; another delivery or a return? | Stay |
| 18 | question, off_topic | Answer from known facts, or one line back to the delivery; repeat the open question | Stay |
| 19 | unclear, or acknowledge while a question is open | Ask one simple question; second time, desk | unclear_count + 1 |
| 20 | abuse with no usable request | Apologise once, give the desk contact | Close as closed_politely |

Any understood message resets `unclear_count`.

## Draft patching
The draft is changed field by field, never replaced as a whole.
- A message changes only the fields it supplies. A day of `none`, a slot of `none` or an absent address part changes nothing.
- A new slot keeps the date; a new day keeps the slot. This handles "yes, but morning".
- A new intent changes `action`. Fields of other actions stay, unused.
- A new pincode resets `address_check` to unchecked.
- A field is cleared only when the customer says to drop it, or when the TMS rejects it. "No" at confirmation clears nothing.
- Every patch that changes what would be written goes back to `awaiting_confirmation` with the whole combined result, revalidated. Nothing is written without a yes to those exact values.

## Opt-out
Opt-out does not wait for the processing lease, the LLM or the TMS. One transaction:
1. Insert the `opt_outs` row.
2. Close this case, and any other open case for the same phone, as opted_out, adding 1 to `version` so a reply in flight is dropped.
3. Add the `opted_out` and `closed` events.
4. Save the confirmation message. It is the only message allowed after the opt-out row exists.
5. Insert the `opt_out` row in `tms_writes`. This is the outbox.

After the commit, the request sends that row like any other write: the same idempotency key, retried until the request's time budget ends. Only then does the worker take over, and after that the desk. The single confirmation is returned whether or not the TMS accepted it. No result of the sync removes the `opt_outs` row or reopens the case.

**Scope.** For a desk tenant the block is by phone number, across all its orders. For an eval tenant it is by AWB, and only cases of that AWB are closed. Reason: every NDR made with `POST /v1/sandbox/ndr` carries the same number (TMS_FINDINGS.md), so a phone does not identify a person there, and one test of STOP would silence every later test on that key. Real customer data must never be loaded under an eval tenant.

A repeated STOP gets no second reply. STOP on a closed case inserts the opt-out and the outbox row and leaves the case as it was. A write already confirmed before the STOP still settles, and its result is recorded without a message.

## Workflows by reason
| Reason | First question | Needed | Write | Desk when |
|---|---|---|---|---|
| CUSTOMER_NOT_REACHABLE | Which day and slot? | Day, slot | reattempt | No reply after one reminder |
| FUTURE_DELIVERY_REQUESTED | Which day and slot? | Day, slot | reattempt | Insists on a date outside the window |
| ADDRESS_ISSUE, "Pincode mismatch" | House and street, landmark, pincode | All three | address | Pincode refused twice |
| ADDRESS_ISSUE, "house number missing" | Same | All three | address | Same |
| ADDRESS_ISSUE, "landmark needed" | Same | All three | address | Same |
| CUSTOMER_REFUSED, "Refused at door" | Do you want it, or return it? | Choice | rto or reattempt | Alleges fraud |
| CUSTOMER_REFUSED, "says not ordered" | Same | Choice | rto or reattempt | Alleges fraud |
| COD_NOT_READY | Pay online, or another day? | Choice | prepaid or reattempt | Reports a failed payment |
| Any other code | Which day and slot? | | | Immediately, with a note |

The reason sets the first question only. Any customer can take any path: someone marked "not reachable" may correct an address.

The address question asks for all three parts because the desk needs them, and the stored address does not show which part is wrong. The TMS itself does not require a landmark.

Wording in four languages is in `replies.yaml`, which `replies.py` loads.

## Dates: `resolve_date(day, slot, now, day_of_month=None)`
`now` is always passed in and must be timezone-aware; a naive value is an error. It is converted to Asia/Kolkata, and every date below is an IST calendar date. A slot has started once the IST time reaches 9:00, 12:00 or 16:00.

A date is valid from today to 3 days ahead, except Sunday. A date and slot are valid if the date is valid and the slot has not started.

1. Turn the day word into a date. A weekday name means its next occurrence, counting today. `later` means beyond the window.
2. If the date and slot are valid, use them.
3. **Sunday or beyond the window:** offer the next valid date after it inside the window. If there is none, offer the last valid date before it.
4. **Slot already started (today):** offer the earliest slot that has not started: later today, or the first slot of the next valid date.
5. Always say the date in full, such as "Monday 28 December, evening".
6. Store the date, not the word. Revalidate it just before writing.

`any` becomes morning, or the next open slot under step 4, and still needs a yes. "Valid" means allowed by these rules. The TMS publishes no slot capacity, so no reply may say a slot is available.

### `day_of_month` (used only with `day="date"`)
| Case | Result |
|---|---|
| Missing, or outside 1 to 31 | No date: ask which day |
| Today's number or later, and exists this month | That date this month |
| Earlier than today, or missing from this month | That date next month. Never a past date |
| Exists in neither month (31 January, asking for 30) | No date: ask which day |
| Result is beyond the window or a Sunday | Step 3, and the customer confirms |

The result carries the reason: `ok`, `sunday`, `window` or `slot_passed`, which picks `confirm_slot`, `offer_sunday`, `offer_window` or `offer_slot_passed`. A second request outside the window goes to the desk.

### Day words, before the slot has started
| Today | Tomorrow | Day after | In 3 days |
|---|---|---|---|
| Monday | Tue | Wed | Thu |
| Tuesday | Wed | Thu | Fri |
| Wednesday | Thu | Fri | Sat |
| Thursday | Fri | Sat | Sat (offer) |
| Friday | Sat | Mon (offer) | Mon |
| Saturday | Mon (offer) | Mon | Tue |
| Sunday | Mon | Tue | Wed |

"(offer)" means the requested day is not allowed, so the agent proposes this one and waits for a yes.

## Closed cases
A closed case never changes stage. Its row and timeline are kept.

| Previous outcome | Message | Result |
|---|---|---|
| any | STOP | Opt-out |
| opted_out | Anything else | Recorded, no reply |
| any other | `acknowledge` ("ok", "thanks") | Repeat the outcome once, then stay silent. No desk work |
| reattempt, address, prepaid, closed_politely | A valid request (reschedule, fix_address, pay_online, refuse, deny_order) | check_shipment. If it allows a change: linked case, then the decision table. Otherwise desk |
| rto, superseded, closed_by_desk | Anything | Desk |
| any | Anything not listed above | Desk |

**Linked case:** a new row with the same `ndr_id` and `previous_case_id` set. It starts at `new`, copies the language and `reminders_sent`, and continues `decision_no`, so its writes never repeat an old idempotency key. It collects missing details in the normal stages.

**Desk:** the linked case is created with stage `awaiting_customer`, owner `human` and reason `after_close`, so it appears in the queue. The customer gets `to_desk` once.

A message sent to a closed case's conversation id is handled by the newest case linked to it, so the evaluator and the chat page keep one id. A change is allowed when the shipment status is `NDR` or `REATTEMPT_SCHEDULED` and it is not opted out (TMS_FINDINGS.md). A changed re-attempt marks the old booking `replaced_at` in the same transaction that saves the new one. The same date and slot as the live booking writes nothing.

## Reminder
One reminder, at `next_action_at`. If there is still no reply at the second time, set owner to human with reason `no_reply`. The database refuses a second reminder.
