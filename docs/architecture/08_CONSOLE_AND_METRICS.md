# 08 Console and metrics

The console answers three questions: what needs me, what happened, and is it working.

## Screens
| Route | Requested screens covered | Content |
|---|---|---|
| /desk | 1, 2 | Summary strip, then the inbox |
| /desk/cases/:id | 3, 4, 5 | Conversation, details, writes, takeover, timeline |
| /desk/results | 6 | Rates by reason, language, and agent or desk |
| /c/:token | | Customer chat page |

**Summary strip:** needs you, contacted, rescues booked, cost per rescue. Each number opens the matching list.

**Inbox tabs:** Needs you, Waiting, Rescued, Closed. Columns: AWB, brand, reason, language, status in words, attempt, waiting since, owner. Order: second attempts first, then oldest. Filters: reason, language, brand, date. Search by AWB.

**Case page:** messages in the centre with intent under each customer message. On the right: shipment, collected details, write status and actions. Below: timeline. The takeover button is fixed at the bottom.

| Situation | Display |
|---|---|
| Unknown write | Amber: "No answer from the TMS yet. Checking." |
| Taken by someone else | "Asha is handling this case." Reply box disabled |
| Opted out | "Customer opted out. Messages are blocked." No reply box |
| Empty queue | "Nothing needs you right now." |
| API error | Keep the last data, with its time, and a retry button |

There are no confidence percentages. The page shows "Understood", "Asked again" or "Sent to desk".

**Data:** TanStack Query polls the inbox every 10 seconds and an open case every 3. Each page has one endpoint. Server state is never copied into another store. Every rule is enforced by the API; a disabled button is only a courtesy.

**Style:** system font, 14 px table text, neutral greys and one blue accent. Red, amber and green mean status only, always with words. Under 768 px the table becomes cards and the details move below the conversation.

## Metrics
Window: NDRs with `attempted_at` in the chosen dates, IST. Eval traffic is excluded. All are live queries. **Count NDRs, not cases:** a chain of linked cases counts once, using its latest outcome, and an `after_close` desk case adds nothing.

| Metric | Numerator | Denominator |
|---|---|---|
| Contacted | Cases with a first message | NDRs |
| Reply rate | Cases with a customer message | Contacted |
| Rescue rate | Cases whose latest re-attempt, address or prepaid write is acknowledged or verified | Contacted |
| Delivered | Rescued shipments the TMS reports as delivered | Rescued. Hidden unless U6 is confirmed |
| Return rate | Cases closed as rto | Contacted |
| Time to resolve | Median of closed_at minus contacted_at | Closed cases, excluding superseded |
| Resolved by | Closed with no operator message or action, against the rest | Closed cases |
| Cost per rescue | LLM cost + messages × rate + hosting share | Rescues booked |

- "Rescue booked" is not a delivery and must never be labelled as one.
- Possible saving is rescues booked × ₹150 to ₹200, labelled "if all are delivered".
- Below 30 cases, show the count instead of a rate.
- WhatsApp cost is an estimate, because the pilot uses a web chat page. Label it so. Rate: ₹0.115 per outgoing
  message before GST, from Meta's India rate card. Hosting is ₹0 on free plans.
