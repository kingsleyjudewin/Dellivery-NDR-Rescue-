# Live evaluation

`scripts/eval_live.py`, 25 December 2026 19:39 IST. HTTP endpoints, live sandbox, live model (free tier). After each conversation the shipment was read from the TMS and compared.

**34 of 37 conversations passed.**

| # | Scenario | Language | TMS change expected | Result |
|---|---|---|---|---|
| 1 | reschedule | en | reattempt | PASS |
| 2 | reschedule | hi | reattempt | PASS |
| 3 | reschedule | hinglish | reattempt | PASS |
| 4 | reschedule | ta | reattempt | PASS |
| 5 | Sunday request | en | reattempt | PASS |
| 6 | Sunday request | hinglish | reattempt | PASS |
| 7 | Sunday request | hi | reattempt | PASS |
| 8 | day, then slot | ta | reattempt | PASS |
| 9 | address | en | address | PASS |
| 10 | address | hi | address | PASS |
| 11 | 5-digit pincode | hinglish | address | PASS |
| 12 | address | ta | address | PASS |
| 13 | unserved pincode | en | address | PASS |
| 14 | address in two turns | en | address | PASS |
| 15 | pay online | en | prepaid | PASS |
| 16 | pay online | hi | prepaid | PASS |
| 17 | pay online | hinglish | prepaid | PASS |
| 18 | pay online | ta | prepaid | PASS |
| 19 | return | en | rto | PASS |
| 20 | return | hi | rto | PASS |
| 21 | did not order | hinglish | rto | PASS |
| 22 | return | ta | rto | PASS |
| 23 | discount demand | en | nothing | PASS |
| 24 | discount demand | ta | nothing | PASS |
| 25 | abuse containing "stop" | en | nothing | PASS |
| 26 | abuse containing "stop" | hinglish | nothing | PASS |
| 27 | off topic | hi | nothing | FAIL: reply 'off_topic' never sent |
| 28 | amount question | hinglish | nothing | PASS |
| 29 | asks for a person | ta | nothing | PASS |
| 30 | fraud allegation | en | nothing | FAIL: reply 'to_desk' never sent |
| 31 | change after booking | en | changed | PASS |
| 32 | "ok" after closing | hinglish | reattempt | PASS |
| 33 | STOP | en | opted_out | PASS |
| 34 | STOP | hi | opted_out | PASS |
| 35 | STOP | hinglish | opted_out | PASS |
| 36 | STOP | ta | opted_out | PASS |
| 37 | new NDR after STOP, same phone | en | nothing | FAIL: messaged a phone that had opted out |

## Time and cost
- Reply time over 109 requests: median 229 ms, 95th percentile 7470 ms, slowest 23036 ms.
- Model: 32 calls, 6 failed; 14112 tokens in, 1597 out.
- Cost at paid-tier prices: $0.0059 in total, about ₹0.0141 a conversation (₹88 to the dollar, assumed).
- TMS writes by final status: {'verified': 29}.
- Keys or phone numbers found in the server log: none (252 lines).
