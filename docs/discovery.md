# Discovery note: NDR rescue pilot

Sources: the client brief, the kick-off call, the sample files and the TMS sandbox. Client figures are theirs and
could not be checked.

## Users
| Person | Needs |
|---|---|
| Customer (English, Hindi, Hinglish, Tamil; sometimes angry) | Say what they want in their own words; no promise that is not kept; STOP means stop |
| NDR desk (lead: Fatima) | See every conversation, take over, not be flooded |
| Ops head (Ritu) | Rescues counted; cost per rescue (over ₹10 needs a case for finance) |
| TMS owner (Karan) | 30 calls a minute per key, pincode check before an address write, no double booking |

## Today's process
About 18% of cash-on-delivery shipments fail on the first attempt. A 40-person desk in Gurugram phones customers
from a spreadsheet and reaches about 35% of them, often after the courier has already marked the parcel for
return. Each return to origin (RTO) costs the brand ₹150 to ₹200, and brands are leaving over it.

## Success metrics
Targets are the client's, to be met in 4 weeks on pilot brands.

| Metric | Baseline | Target | How measured | Can the sandbox prove it? |
|---|---|---|---|---|
| RTO rate | 31% | Below 24% | Shipments returned ÷ all failed shipments, from TMS final status, 4 weeks of pilot brands against the 4 weeks before | **No.** It has no courier outcome |
| Re-attempt success | Not given | Above 70% | Delivered ÷ re-attempts booked, from TMS delivery status | **No.** It never reports "delivered" |
| Median time to resolve | Not given | Under 2 hours | First message to outcome written in the TMS; the console shows the median | **Partly.** Timing is real, customers are testers |
| Reach after a failed attempt | About 35% reached, late | Every customer within 30 minutes | Failed-attempt time to first message | **Partly.** One live trial took 7 minutes |
| Cost per rescued shipment | Not given | ₹10 or less | Messages plus AI tokens ÷ rescues booked | About ₹0.46 per contacted customer. Live ₹15.5 (27 Dec; few sandbox replies). ₹0.92 is an estimate assuming half are rescued |

The console counts "rescues booked": a new slot, address or payment change the TMS accepted. It is not a delivery.

## Scope
- Failed deliveries (all five courier reasons) recovered by chat in English, Hindi, Hinglish and Tamil.
- New slot (today to 3 days ahead, never Sunday), corrected address with pincode check, online payment, return.
- One reminder, then the desk. STOP stops messages. The desk sees every case, takes over, acts and closes.
- TMS rate limit, retries and no double booking. Masking before AI calls. Cost per rescue.

## Non-scope
- Real WhatsApp or SMS sending, and voice calls. A web chat page stands in for the channel.
- Refunds, discounts or free delivery: never offered.
- Delivery and RTO reporting: the sandbox has no data for it.
- Operator accounts and roles beyond a desk login and a limited reviewer login. More than one server instance.

## Risks
| Risk | Effect | Response | Left open |
|---|---|---|---|
| A lost TMS response leads to a second booking | Courier penalised | Saved first, same key on retry, read back, one live booking per order | None seen |
| The TMS is down | Changes delayed | Customer told "will confirm", never "booked"; retried; desk after 30 minutes | Slow replies (about 70 s) |
| Personal data reaches the AI | Legal breach | Numbers, emails and held names and addresses masked; address messages read locally | Pattern matching can miss a name or place |
| The agent misreads a customer | Wrong change | Fixed rules, restated, needs a yes | Hindi and Hinglish wording not checked by a native speaker |
| Many silent customers | Desk flooded | One reminder, brand filter, limit on old cases | Queue needs staff or a closing rule |

## Where the brief and reality pull apart
| Said | Found | Decision |
|---|---|---|
| Reach every customer within 30 minutes | The free host sleeps; 30 calls a minute; 50 open cases at once | New failures read every 20 minutes; needs the pinger, a free place and a working TMS |
| Success: fewer returns, more delivered re-attempts | No delivery report exists | Count "rescues booked" only |

## Questions for the client
1. WhatsApp or SMS, and who owns the business number and templates?
2. Quiet hours (473 of 2,000 sample failures fall between midnight and 6 AM), against the 30-minute target?
3. Can the TMS report delivery? Without it two of the three targets cannot be measured.
