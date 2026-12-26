# 01 Ground truth

Labels: **F** verified fact, **R** requirement, **A** assumption, **U** unknown.

## Sources
| Source | State |
|---|---|
| Client brief, kick-off transcript, README, 2,000 events, 300 conversations | Read in full |
| TMS documentation | Read, then probed live on 25 December (`TMS_FINDINGS.md`) |
| Existing repository | None supplied; greenfield |
| Official rules page | Read: four criteria, no weights |
| Round 2 brief with marks | Supplied 26 December; features against it are listed in the root README |

## Requirements
| Label | Statement | Source |
|---|---|---|
| R | Two evaluation endpoints with exact schemas; reply only after the action finishes | Challenge prompt |
| R | English, Hindi, Hinglish, Tamil | Prompt, transcript |
| R | Never double-book a re-attempt | Brief |
| R | No customer phone numbers or addresses in third-party AI logs | Brief |
| R | After STOP: call opt-out, never message again | Brief, transcript |
| R | No promise of refund, discount or free delivery | Brief |
| R | Re-attempt: today to 3 days ahead, no Sunday, three slots | Brief, TMS docs |
| R | One reminder, then the desk | Transcript |
| R | Desk sees all conversations and can take over | Brief |
| R | Check the pincode before writing an address | Transcript |
| R | Contact within 30 minutes; median resolution under 2 hours | Brief |
| R | Show rescues and cost per rescue; above ₹10 needs an explanation | Transcript |

## Facts
| Label | Statement |
|---|---|
| F | Reasons: not reachable 757, address 462, later delivery 270, refused 266, cash not ready 245 |
| F | 1,015 of 2,000 events are second attempts |
| F | `preferred_language` is empty on 613 events and is never Hinglish |
| F | Where it is filled, city determines language: Chennai and Coimbatore `ta`; Bengaluru, Hyderabad, Pune `en`; Delhi, Jaipur, Lucknow, Mumbai, Patna `hi` |
| F | Every stored address has a digit in line 1 and a pincode that fits its city, so the record does not show the fault |
| F | Gold conversations: 129 distinct opening messages in 300 |
| F | 4 gold messages contain "stop" as abuse, with no opt-out expected |
| F | Gold re-attempts falling on Sunday: 50 of 97 if today is Friday, 47 of 97 if Saturday |
| F | All 209 gold re-attempt, address, prepaid and return cases have a confirmation turn |
| F | NDR feed: 50 per page, so a full sweep of 2,000 takes 40 requests |
| F | Each API key gets its own copy of the events with its own AWB and NDR ids |
| F | Karan says the TMS dedupes on `Idempotency-Key`, and does not without it |

"18% of COD orders fail" and "₹150 to ₹200 per return" are the client's figures. The pack cannot confirm them. "2,000 D2C brands" is only in the prompt; the pack has 10 brands.

## Assumptions
| ID | Assumption | If wrong |
|---|---|---|
| A1 | A second re-attempt does not replace the first | Allow changes after booking (06) |
| A2 | The same key with the same body returns success and does not write twice | Rely on read-back; send unknowns to the desk |
| A3 | `GET /v1/shipments/{awb}` shows each change | Accept a 2xx as final; show "accepted", not "verified" |
| A4 | A new address normally keeps the shipment's city | Ask for the city |
| A5 | Same-day slots start at 9:00, 12:00 and 16:00 | Change `SLOT_STARTS` |
| A6 | Reminder at 45 minutes, desk at 90 | Change configuration |
| A7 | An address fix needs no separate booking (matches the gold data) | Ask for a slot after the address |

Tested on the sandbox on 25 December: **A1 is false**, A2 and A3 are true. U1, U2 and U7 are answered in `TMS_FINDINGS.md`; U6 was not observed.

## Unknowns
As raised on 25 December. Since then: U1, U2 and U7 were answered by the sandbox, U3 by the brief, and U5 is set by the operator. U8 is answered for Tamil replies only. U4 and U6 are open.

| ID | Question | Who or what answers it | Blocks |
|---|---|---|---|
| U1 | Response shapes for NDR, shipment, pincode and errors | `tms_probe.py` | `tms/verify.py` |
| U2 | A1, A2, A3 | `tms_probe.py` | Final write protocol |
| U3 | Marks, bonus items, evaluator timeout | Round 2 brief | Priorities, time budget |
| U4 | Quiet hours: 473 events fall between midnight and 6 AM IST | Ritu | Outbound timing |
| U5 | Desk contact to give an angry customer | Fatima | `DESK_CONTACT` |
| U6 | Does the shipment ever show "delivered" | `tms_probe.py` | Delivered metric |
| U7 | Which shipment statuses still accept a change | `tms_probe.py` | Reopening; until then it goes to the desk |
| U8 | Are the Hindi, Hinglish and Tamil words and replies right | A native speaker | `vocabulary.yaml`, `replies.yaml` |

## Risks
| Risk | Chance | Impact | Response |
|---|---|---|---|
| Time runs out | High | Fatal | Fixed cut order in 11; core live by Saturday 10 AM |
| Live TMS differs from the docs | Medium | High | Run the probe first; all TMS shapes stay in one file |
| Evaluator uses the same key and shares the 30 per minute | High | High | Fewest possible calls; honour Retry-After |
| Agent only fits the 300 samples | High | High | 60 new hard messages, kept out of prompt writing |
| Author cannot explain the code | Medium | High | Small modules, plain SQL, rehearsal |
