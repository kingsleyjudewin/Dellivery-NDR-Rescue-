# TMS findings
Measured against the live sandbox on 25 December 2026 with `scripts/tms_probe.py` (164 calls, one tenant,
test NDRs only). The raw report is git-ignored.

## Response shapes (U1)
| Call | Shape |
|---|---|
| `POST /v1/sandbox/tenants` | returns the API key |
| `GET /v1/ndr` | `{data: [ndr], page, per_page, total, next_page}`. An unknown `awb` is **200 with an empty list**, not 404 |
| NDR | `ndr_id, awb, brand, reason_code, courier_remark, attempt_no, attempted_at, payment_mode, cod_amount, customer{name, phone, preferred_language}, address{line1, city, pincode}, items[{sku, name, qty}], status` |
| `GET /v1/shipments/{awb}` | `awb, brand, status, payment_mode, cod_amount, address{line1, landmark, city, pincode}, next_attempt{date, slot} or null, payment_link, opted_out, timeline[{at, event, detail}]` |
| A write | the shipment, without the timeline |
| `GET /v1/pincodes/{p}` | `{pincode, valid, serviceable}`. Always 200. `valid` is false for a wrong length |
| `POST /v1/sandbox/ndr` | 201 with the NDR |

## Values seen
| Field | Values |
|---|---|
| shipment status | `NDR`, `REATTEMPT_SCHEDULED`, `RTO_CONFIRMED` |
| payment_mode | `COD`, `PREPAID_PENDING` (after the payment-mode write; `PREPAID` itself was not seen) |
| timeline events | `DELIVERY_FAILED, REATTEMPT_SCHEDULED, ADDRESS_UPDATED, PAYMENT_LINK_SENT, RTO_CONFIRMED, CUSTOMER_OPTED_OUT` |
| Serviceable | 400013, 400021, 411021, 110016, 110033, 560038, 600020, 500032, 226010, 800012, 641012 |
| Not serviceable | **560001**, 302001, 000000, 999999 |

## Errors
`{"error": {"code", "message"}}`
| Status | Code |
|---|---|
| 401 | `UNAUTHORIZED` |
| 404 | `NOT_FOUND` |
| 409 | `OPTED_OUT` (re-attempt after opt-out) |
| 422 | `SUNDAY, BAD_DATE, BAD_SLOT, BAD_PINCODE, NOT_SERVICEABLE, BAD_MODE` |
| 429 | `RATE_LIMITED`, with `Retry-After` in seconds (45 seen) |
| 500 | `INTERNAL`, "Upstream timeout" |

## Failure rate and latency
- 500s: 10 of 164 calls (6%); 3 of 60 in a plain read sample. All ten were reads.
- **No write returned 500** in about 90 writes, so whether a failed write is applied was not observed.
- Latency: median 77 ms, 95th percentile 138 ms, slowest 330 ms.

## Assumptions and unknowns
| ID | Answer |
|---|---|
| A1: a second re-attempt does not replace the first | **False.** `next_attempt` shows only the latest. The timeline keeps both events, so whether the courier's run holds one or two is not visible |
| A2: same key and body writes once | **True.** No second timeline event. The same key with a *different* body also returns 200 and is silently ignored, so a 2xx proves nothing if a key were reused |
| Without a key, or with a new key | A second event every time, including for opt-out, return and payment link |
| A3: the shipment read shows each change | **True** for re-attempt, address, payment mode, return and opt-out |
| U2 | A1 to A3 above. `TMS_KEYS_DEDUPE=true` |
| U6: does a shipment ever show delivered | **Not seen.** No delivered status appeared. The delivered metric stays hidden |
| U7: which statuses accept a change | The TMS accepted changes after booking **and after a return**. It refused only a re-attempt after opt-out |

## Things the TMS does not check, so this system must
- It accepted "today morning" at 18:16 IST. Slot start times are our rule only.
- It accepted an address with no landmark or no city.
- It accepted a re-attempt and an address change after `RTO_CONFIRMED`.

## What follows
- A change after a booked re-attempt is allowed (01, A1). Only the latest booking is live; the old row is marked `replaced_at`.
- A linked case is allowed only when the shipment status is `NDR` or `REATTEMPT_SCHEDULED` and `opted_out` is false.
- Read-back treats `PREPAID_PENDING` as the payment change.

## Phone numbers
The 200 seeded NDRs read had 200 different phone numbers. `POST /v1/sandbox/ndr` gave **the same number every
time**. Suppression after STOP is by phone, as designed, so after one STOP on a key every NDR later created on
that key starts with no messages. Test STOP last, or on its own key.


## Sandbox outage seen on 26 Dec 2026 (from about 16:15 IST)
| Call | Result |
|---|---|
| `POST /v1/sandbox/ndr` | `500 {"error":{"code":"INTERNAL","message":"Unexpected error"}}` on all five test keys, with a full, partial or empty body; still failing over the following minutes |
| `POST /v1/sandbox/tenants` | the same 500 |
| `GET /v1/ndr` | 200 |

### Direct writes, outside the app
At 16:52 IST, on a test key and unused pre-loaded NDRs, each with a fresh `Idempotency-Key`, in the request
shape that succeeded on 25 Dec. Every one answered `500 INTERNAL Unexpected error`:
`reattempt` (with and without `note`), `address`, `payment-mode`, `rto`, `opt-out`.
The same single re-attempt was also refused at about 16:34, 16:47 and 16:49. The cause is the sandbox, not the app.

The live test therefore used pre-loaded NDRs on existing keys instead of newly created ones.
