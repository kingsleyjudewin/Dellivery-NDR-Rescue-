# 08 Console and metrics

The console answers three questions: what needs me, what happened, and is it working.

## Screens
| Route | Requested screens covered | Content |
|---|---|---|
| /desk | 1 | Command center: figures, needs-you, latest activity, seven days, reason and language |
| /desk?view=all (or needs_you, waiting, rescued, closed) | 2 | Shipments |
| /desk/cases/:id | 3, 4, 5 | Conversation, takeover, timeline, recovery, shipment, TMS writes |
| /desk/results | 6 | Analytics: rates by reason, language, and agent or desk |
| /c/:token | | Customer chat page |

**Figures:** failed deliveries, contacted, closed, rescues booked, rescue rate, possible saving. Each opens the matching list.

**Shipments:** columns AWB, brand, reason, language, status in words, attempt, handled by, last activity; sortable over the rows loaded. Order from the server: second attempts first, then oldest. Filters: reason, language, brand, date. Search by AWB from any page.

**Case page:** messages with intent under each customer message, takeover controls directly under them, then the timeline. On the right: recovery details, shipment, TMS writes and actions. Return and stop-messages ask for confirmation.

| Situation | Display |
|---|---|
| Unknown write | Amber: "No answer from the TMS yet. Checking." |
| Taken by someone else | "Asha is handling this case." Reply box disabled |
| Opted out | "Customer opted out. Messages are blocked." No reply box |
| Empty queue | "Nothing needs you right now." |
| API error | Keep the last data, with its time, and a retry button |

There are no confidence percentages. The page shows "Understood", "Asked again" or "Sent to desk".

**Data:** TanStack Query polls the inbox every 10 seconds and an open case every 3. Each page has one endpoint. Server state is never copied into another store. Every rule is enforced by the API; a disabled button is only a courtesy.

**Style:** see `docs/design-system.md`. Status is a dot with words. Below 1280 px the table becomes cards.

## Metrics
Window: NDRs with `attempted_at` in the chosen dates, IST. Eval traffic is excluded. All are live queries. **Count NDRs, not cases:** a chain of linked cases counts once, using its latest outcome, and an `after_close` desk case adds nothing.

| Metric | Numerator | Denominator |
|---|---|---|
| Contacted | Cases with a first message | NDRs |
| Reply rate | Cases with a customer message | Contacted |
| Rescued % (rescue rate) | Cases whose latest re-attempt, address or prepaid write is acknowledged or verified | Contacted |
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
