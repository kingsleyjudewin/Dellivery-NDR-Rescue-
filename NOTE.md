# Note to Ritu: NDR rescue pilot

**A booked rescue is not a confirmed delivery.** The sandbox never showed a "delivered" status, so nothing here
proves that a parcel reached anyone. I cannot yet measure your RTO or re-attempt targets.

## What works
- The agent asks in English, Hindi, Hinglish or Tamil, repeats the date or address back, and writes only after a yes.
- New slot, corrected address (pincode checked first), switch to online payment, return, STOP.
- A booking is saved before it is sent and retried with the same key, so a lost answer does not book twice.
- One reminder, then your desk. Your team sees every conversation, can take over, act and close.

## Brands
The live app contacts customers of **every brand** (10 in the sample). The agent holds at most 50 cases, and the
brand holding the fewest is served first, so one brand cannot take them all. `PILOT_BRANDS` can narrow this; unset
or empty means all. Cases handed to the desk no longer count towards the 50, so the desk queue can grow large.

## What is not done
- **No message reaches a phone.** Customers use a web chat link; there is no WhatsApp or SMS connection.
- Free hosting: **new NDRs are not picked up while nobody is using the app**, so "within 30 minutes" is not met.
- One shared desk password. A native speaker reviewed the Tamil replies on 26 December 2026 and changed nothing. Hindi and Hinglish have not been reviewed by a native speaker, and neither have the words the app recognises by itself.
- The free AI service is often slow or unavailable; a word list then handles simple replies.

## Where the brief and the call pull apart
| Said | Also said | What I did |
|---|---|---|
| Reach every customer within 30 minutes | 473 of 2,000 sample failures fall between midnight and 6 AM | No quiet hours unless you set them |
| Reach every customer | The TMS allows 30 calls a minute per key, and drops webhooks | Poll the TMS; share places between brands, second attempts first within that, at most 50 cases with the agent at once |
| Success: fewer returns, more delivered re-attempts | The sandbox reports no delivery | Count "rescues booked" and call them that |

## Cost per rescued shipment: estimate ₹0.92
From 30 test conversations (15 rescues booked) on my machine: 116 messages at ₹0.115 each before GST (Meta's
India rate card) plus AI tokens at paid prices, ₹90 a dollar. Nothing was billed. Excludes GST, hosting (free
now; about $13 a month if paid), and your desk's time. It is well under your ₹10.

## Results from the live system, 26 December
- Booking, address change, online payment, return and STOP each changed the TMS exactly once.
- For 20 to 30 minutes the sandbox refused every write. Customers were not told anything was booked, and the four
  saved changes arrived afterwards, once each.
- Angry customers are told to contact "the Dellivery help desk", with no number or email. Please give us one.
- The test found two faults, both fixed: silent customers had stopped all new contact, and an old booking could be
  sent after its date.
- The live screen showed ₹35 per rescue after 101 contacts and 1 booking. They were test contacts that nobody
  answered, so it is not a usable cost figure.

## You need to decide
1. Which channel: WhatsApp (needs a business number and approved message templates) or SMS.
2. Quiet hours, against the 30-minute target.
3. The desk contact that angry customers are given.
4. Paid hosting, so new failures are contacted when nobody is watching.
5. Whether your TMS can report delivery. Without it the targets cannot be measured.

## Next steps
Connect one channel; pilot one brand; have native speakers check the wording; add personal desk logins; match
rescues to delivery results for four weeks before claiming any change in returns.
