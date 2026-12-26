# Discovery note: NDR rescue pilot

Sources: `Pilot pack/client_brief.md`, the kick-off call transcript, the sample files and the TMS sandbox.

## Problem
About 18% of cash-on-delivery shipments fail on the first attempt. A 40-person desk phones customers from a
spreadsheet and reaches about 35%, often after the parcel is already marked for return. Each return costs the
brand ₹150 to ₹200.

## Who it is for
| Person | Needs |
|---|---|
| Customer (English, Hindi, Hinglish, Tamil; sometimes angry) | Say what they want in their own words; no promises that are not kept; STOP means stop |
| NDR desk (Fatima) | See every conversation, take over, not be flooded |
| Ops head (Ritu) | Rescues counted, cost per rescue (over ₹10 needs a case to finance) |
| TMS owner (Karan) | 30 calls a minute per key, pincode check before an address write, no double booking |

## What must be true
- Re-attempt today to 3 days ahead, never Sunday, morning, afternoon or evening.
- Nothing is written without the customer's yes. A retry never books twice (`Idempotency-Key`).
- No phone number or address goes to a third-party AI log.
- No discounts, refunds or free delivery. One reminder, then the desk.

## Where the brief and reality pull apart
| Said | Found | Decision |
|---|---|---|
| Reach every customer within 30 minutes | The free host sleeps; 30 calls a minute; 50 cases at once | New NDRs read every 20 minutes. Met only with the pinger, a free place and a working TMS. One live trial on 26 Dec: 7 minutes |
| Success: fewer returns, more delivered re-attempts | The sandbox never reports "delivered" | Count "rescues booked" only |
| The TMS "returns 500s sometimes. Retry." | On 26 Dec every write returned 500 from about 16:30 until between 16:52 and 17:01 IST | Save first, retry with the same key, never say "booked" early |
| Poll; the webhook drops events | Confirmed by design | Poll; the webhook only wakes the worker |

## Assumptions still open
- A web chat page stands in for WhatsApp or SMS: **no real messages are sent**.
- Some names and places can still reach the AI; masking is pattern matching.
- The judge's and client's reply timeout is unknown; a confirmation can take about 70 s while the TMS is failing.
- A native speaker reviewed the Tamil replies on 26 December 2026 and changed nothing. Hindi and Hinglish have not been reviewed by a native speaker, and neither have the words the app recognises by itself.

## Questions for the client
1. WhatsApp or SMS, and who owns the business number and templates?
2. Quiet hours, against the 30-minute target?
3. Can the TMS report delivery? Without it the success targets cannot be measured.
4. Which desk contact are angry customers given?

## What the live test and review taught us (26 Dec 2026)
- A returned shipment could still be booked, a second request in one message was lost, and several ways of saying
  "stop" were missed. All fixed and, except where the README says otherwise, retested live.
- A new address kept the old city. The city is now read back with the address.
- Silent customers filled the 50-case limit and stopped all new contact. Fixed.
- A saved booking could be sent after its date had passed. Fixed.
- The sandbox write outage was a real test: nothing was claimed as booked, and four saved writes arrived once each.
- Following the client, a silent customer goes to the desk. At 2,000 failures that queue needs staffing or a filter;
  all 10 brands are contacted, so use the brand filter.
