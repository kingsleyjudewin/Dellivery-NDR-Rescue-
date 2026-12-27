# Note to Ritu: NDR rescue pilot (26 December 2026)

**A booked rescue is not a confirmed delivery.** The sandbox never reports "delivered", so nothing here shows that
a parcel reached anyone, and I cannot yet measure your RTO or re-attempt targets.

## What works
- Chat in English, Hindi, Hinglish or Tamil: new day, corrected address (city and pincode read back), online
  payment, return, or stop. Nothing is written to the TMS without a yes.
- All 10 brands; one brand cannot take every place. Failures from the last 24 hours go first (newest change,
  tested offline only).
- With no desk page open, one new test failure was messaged after 7 minutes (26 December, one trial).
- One reminder, then your desk. Your team sees each conversation, takes over, acts and closes.

## What does not work yet
- **No real WhatsApp or SMS messages.** Customers use a web chat link; nothing reaches a phone.
- **Some names and places can still reach the AI**, mainly ones with no clue word, and some Hindi or Tamil locality names.
- Hindi and Hinglish wording is **not reviewed by a native speaker** (Tamil was, on 26 December).
- Free AI and hosting: the AI is often slow (a word list then handles simple replies), and new failures are read
  only while the free server is kept awake by a pinger.
- "Release" (for a stuck TMS change) is **tested offline only**. One shared desk password.

## Where the brief and the call pull apart
| Said | Also true | What I did |
|---|---|---|
| Reach every customer within 30 minutes | The agent holds 50 cases; the TMS allows 30 calls a minute | New failures only, when a place is free. Failures over a day old get at most 10 places, about 7 an hour |
| Reach every customer | 473 of 2,000 sample failures fall between midnight and 6 AM | No quiet hours unless you set them |
| Silent customers go to the desk | 2,000 failures and few replies | Followed; the queue grows fast and needs staff or a rule |
| Fewer returns, more delivered re-attempts | No delivery report exists | Count "rescues booked", and call them that |

## Cost per rescued shipment: ₹15.5 live, ₹0.92 estimate
About ₹0.46 per contacted customer. Live cost per rescue, read from the console on 27 December: ₹15.5 (10 booked, 328
contacted, 17 replied; priced from message and token counts, nothing billed). It is high because sandbox customers
rarely reply, and it is over your ₹10 line. ₹0.92 is an estimate that assumes half are rescued: 30 test conversations on my machine, 15 rescues booked (a 50% rate that real customers will not match);
116 messages at ₹0.115 each before GST (Meta's India rate card); AI tokens at paid prices; ₹90 a dollar. Excludes
GST, hosting (free now, about $13 a month paid) and desk time. Nothing was billed.

## Decisions for you
1. Channel: WhatsApp (business number and approved templates) or SMS.
2. Quiet hours, against the 30-minute target.
3. Which contact angry customers are given (today: a public email set for the pilot).
4. Paid hosting, a paid AI tier, and how much desk queue your team can carry.
5. Whether your TMS can report delivery. Without it the targets cannot be measured.

## Next steps
Connect one channel; pilot one brand; have native speakers check Hindi and Hinglish; give each operator a login;
match rescues to delivery results for four weeks before claiming any change in returns.
