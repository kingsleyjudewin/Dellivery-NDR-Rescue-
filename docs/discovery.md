# Discovery note: NDR rescue pilot

## 1. Users
- **Customer:** fix a failed delivery in their own words and language, and a STOP that works.
- **NDR desk (40 people in Gurugram, lead Fatima):** see each conversation, take it over, get only what needs a person.
- **Ritu, head of last-mile operations:** lower returns, a count of rescues, and the cost of each one.
- **Brands (10 in the data):** fewer returns, and no refund, discount or free delivery promised in their name.

## 2. Today's process
1. The courier fails to deliver. About 18% of cash-on-delivery shipments fail on the first attempt.
2. The failure is recorded as an NDR with a reason. In 2,000 sample events: not reachable 757, address 462, later date 270, refused 266, cash not ready 245.
3. The desk calls customers from a spreadsheet.
4. It reaches about 35% of them.
5. The call usually comes after the courier has marked the parcel for return.
6. The parcel goes back to origin. Freight costs the brand ₹150 to ₹200.

It breaks at steps 4 and 5: most customers are not reached, the rest late. Brands are leaving over return rates.

## 3. Success metrics
Targets are for pilot brands, in 4 weeks.

| Metric | Today | Target | How to measure |
|---|---|---|---|
| RTO rate | 31% on pilot brands | Below 24% | Returned / shipped cash-on-delivery orders, from TMS final status. The brief does not define it, so agree this with Ritu first. |
| Re-attempt success | Not given | Above 70% | Delivered ÷ re-attempts booked, from TMS delivery status |
| Median time to resolve | Not given | Under 2 hours | First message to outcome written in the TMS |
| First message | Not given | Within 30 minutes of the failed attempt | Failed-attempt time to first message |
| Cost per rescue | Not given | ₹10 or less | Messages plus AI tokens ÷ rescues booked. Live on 27 December: ₹15.5 per rescue (few sandbox customers reply), about ₹0.46 per contacted customer. ₹0.92 is an estimate that assumes half are rescued |

The sandbox reports no deliveries, so RTO rate and re-attempt success cannot be proved here.

## 4. Scope
- A web chat for all five failure reasons, in four languages.
- A new slot (today to 3 days ahead, no Sunday), a corrected address with pincode check, online payment, or return.
- Nothing is written to the TMS without the customer's yes. "Booked" is said only after the TMS accepts.
- New failures are contacted by a background job. One reminder, then the desk. STOP stops messages.
- A desk console: list, filters, takeover, actions, metrics.
- A browser voice call, 5 a day. It is not a phone call.

## 5. Non-scope
- **WhatsApp and SMS:** no business number or templates; nothing reaches a phone.
- **Phone calls:** The voice provider could not issue a number during the build. The browser call uses the same rules.
- **Refunds, discounts, free delivery:** the client forbids promising them.
- **Delivery and RTO reports:** the sandbox has no data for them.
- **Staff accounts and roles:** one desk password and a limited reviewer login are enough for a pilot.
- **A second app server:** the rate limiter is held in memory.

## 6. Risks
| Risk | What could happen | What we do about it |
|---|---|---|
| A TMS response is lost | A second booking; the courier is penalised | Save first, resend with the same key, read back. The database allows one live booking per order |
| The TMS is down | Changes arrive late | Tell the customer it will be confirmed, never "booked". Retry; after 30 minutes the desk takes it |
| Personal data reaches the AI | A legal breach | Mask before every AI call. Some names and places can still get through |
| A message is misread | A wrong change | The AI only labels; fixed rules decide. Hard test, first run: 54 of 60. Hindi is not checked by a native speaker |
| Few customers reply | The desk queue floods: 302 waiting on 27 December | One reminder, a limit on old failures. The queue still needs staff or a closing rule |
| Free AI and hosting limits | Slow or missed contact: 50 open cases, about 500 AI calls a day | A word list covers simple replies. A pilot needs paid plans |
