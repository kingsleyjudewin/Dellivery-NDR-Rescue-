# 06 Recovery rules

Three independent fields describe a case: **stage** (where the conversation is), **owner** (who may reply) and the latest **write status** (07).

## Stages
| Stage | Meaning | Allowed next | Time limit |
|---|---|---|---|
| new | Known, not contacted | awaiting_customer, closed | Contact at once |
| awaiting_customer | A question is open | awaiting_customer, awaiting_confirmation, executing (opt-out only), closed | Reminder at 45 min, desk at 90 min |
| awaiting_confirmation | Exact details repeated back | executing, awaiting_customer, awaiting_confirmation, closed | Same |
| executing | A write is in progress | closed, awaiting_customer (rejected) | Worker continues; desk after 30 min |
| closed | Outcome recorded | awaiting_confirmation (see reopening) | None |

Anything else is refused by `store.advance(case_id, from_stage, to_stage, version)`, the only function that changes a stage.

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

## Decision table: `rules.decide`
Checked from the top. The first matching row applies.

| # | Condition | Reply | Effect |
|---|---|---|---|
| 1 | opt_out | "We won't message you again" | Write opt_out; close as opted_out |
| 2 | wants_human | Desk will help | Owner human |
| 3 | Stage executing | Still confirming; a new request goes to the desk | No second write |
| 4 | yes, stage awaiting_confirmation | None until the write settles | Write the draft |
| 5 | no, stage awaiting_confirmation | Ask what to change | Clear the draft |
| 6 | reschedule with day and slot | Repeat back with a real date | awaiting_confirmation |
| 7 | reschedule missing day or slot | Ask only for the missing part | Stay |
| 8 | Address complete, pincode served | Repeat the address back | awaiting_confirmation |
| 9 | Address incomplete, or pincode wrong or not served | Ask only for that field | Stay |
| 10 | pay_online | "Switch this order to online payment?" | awaiting_confirmation |
| 11 | deny_order | "Someone at home may have ordered it. Shall we return it?" | awaiting_confirmation, draft rto |
| 12 | refuse | "Shall we return this order?" | awaiting_confirmation, draft rto |
| 13 | wants_offer | Cannot offer that; another delivery or a return? | Stay |
| 14 | question | Answer from known facts, then repeat the open question | Stay |
| 15 | off_topic | One line back to the delivery | Stay |
| 16 | abuse with no usable request | Apologise once, give the desk contact | Close as closed_politely |
| 17 | unclear | Ask one simple question; second time, desk | unclear_count + 1 |

A new request while waiting for confirmation (rows 6 to 12) replaces the draft and asks again. This handles changed minds and "yes, but morning". Any understood message resets `unclear_count`.

Closing as opted_out or closed_politely happens with the reply. The opt-out row is stored before the TMS call, so contact stops even if the TMS is down.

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

The address question asks for all three parts because the TMS endpoint requires them, and the stored address does not show which part is wrong.

Wording in four languages is in `replies.yaml`, which `replies.py` loads.

## Dates: `resolve_date(day, slot, now)`
All dates are in IST. A date is valid from today to 3 days ahead, except Sunday.

1. Turn the day word into a date.
2. If valid, use it. For today, the slot must not have started (A5).
3. If not valid, offer the next valid date in the window. If none is later, offer the last valid date before it.
4. Always say the date in full, such as "Monday 28 December, evening".
5. Store the date, not the word. Check it again just before writing, in case midnight has passed.

| Today | Tomorrow | Day after | In 3 days |
|---|---|---|---|
| Monday | Tue | Wed | Thu |
| Tuesday | Wed | Thu | Fri |
| Wednesday | Thu | Fri | Sat |
| Thursday | Fri | Sat | Sat (offer) |
| Friday | Sat | Mon (offer) | Mon |
| Saturday | Mon (offer) | Mon | Tue |
| Sunday | Mon | Tue | Wed |

"(offer)" means the requested day is not allowed, so the agent proposes this one and waits for a yes. `any` slot becomes morning, still with confirmation.

## Reopening a closed case
| Outcome | New request | Result |
|---|---|---|
| address, prepaid, closed_politely | Any valid action | Reopen and confirm |
| reattempt | Change of day | Desk, until A1 is tested |
| rto | Changed mind | Desk |
| opted_out | Anything | Recorded, no reply |
| superseded, closed_by_desk | Anything | Desk |

## Reminder
One reminder, at `next_action_at`. If there is still no reply at the second time, set owner to human with reason `no_reply`. The database refuses a second reminder.
