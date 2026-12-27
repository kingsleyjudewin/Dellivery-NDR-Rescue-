# Dellivery Rescue

Recovers failed deliveries (NDRs) by chat, in English, Hindi, Hinglish and Tamil. A pilot on the TMS sandbox:
it has a web chat page and sends nothing to phones. A booked rescue is not a confirmed delivery.

**Live link:** <https://dellivery-rescue.onrender.com> (a sleeping free server takes about a minute to wake)

## Test login
Desk console: <https://dellivery-rescue.onrender.com/desk>. Type any name, and the password `judge-dellivery-2026`.

This reviewer login is meant to be public. It can view, filter, take over a case and open the customer's chat. On a
case it holds it can reply, hand back and close. It cannot change a booking, address or payment from the desk, or
check or release a TMS write. It sees no phone numbers, and the chat page it opens hides them too.

### Play the customer and the desk
1. **Desk window:** sign in, open **Shipments**, then the **Waiting** tab, and open a case whose reason is
   "Not reachable". On the Shipment card, open **Customer chat** and put that tab in a second window beside the first.
2. **Customer window:** send `tomorrow evening`. The agent asks you to confirm. Do not answer yet: the desk window
   now shows your message and what was read from it.
3. **Desk window:** click **Take over**, type a reply and click **Send**.
4. **Customer window:** your desk reply appears within a few seconds. Send anything back: the agent stays silent.
5. **Desk window:** click **Hand back to agent**. In the customer window send `tomorrow evening`, then `yes`: the
   desk window shows the booking under **TMS write-back**, and the case closes.

Please hand back what you take over. **Close case** ends a case for good. The chat page takes at most 20 messages
for an order in 10 minutes.

## Try a conversation
The two evaluation endpoints are open. Use a sandbox key of your own, so nothing is shared:

    TMS=https://d2fx6o52qv8n2b.cloudfront.net
    APP=https://dellivery-rescue.onrender.com
    curl -X POST $TMS/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"try"}'   # gives api_key
    curl "$TMS/v1/ndr?status=open" -H "authorization: Bearer $KEY"                                # pick an awb
    curl -X POST $APP/api/eval/conversations -H 'content-type: application/json' \
         -d "{\"awb\":\"$AWB\",\"tms_api_key\":\"$KEY\"}"                                       # gives conversation_id
    curl -X POST $APP/api/eval/conversations/$ID/messages -H 'content-type: application/json' \
         -d '{"text":"kal shaam ko aa jao"}'

## Feature status
| Brief item | Status | Proof and limits |
|---|---|---|
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md), two printed pages |
| M2 TMS client: retries, backoff, rate limit, pagination, idempotent writes | Done | [app/tms](app/tms), [tests/test_writer.py](tests/test_writer.py) (100 lost responses, 100 bookings), [tests/test_tms_client.py](tests/test_tms_client.py) |
| M3 Conversation per failure reason, in the customer's language | Done | [app/agent/rules.py](app/agent/rules.py), [live results](#results). Hindi and Hinglish wording not checked by a native speaker; the one reminder is tested offline only |
| M4 Outcomes written to the TMS; timeline per shipment | Done | [tests/test_service.py](tests/test_service.py), [docs/EVAL_LIVE.md](docs/EVAL_LIVE.md) |
| M5 Console: list, filters, conversation, takeover, metrics | Done | [web/src](web/src), [screenshot](docs/evidence/analytics-desktop.jpg) (27 December) |
| M6 PII masked in prompts and logs; no offers; STOP | Partly | [tests/test_private.py](tests/test_private.py), [tests/test_log_masking.py](tests/test_log_masking.py). Offers and STOP are done; masking works by patterns and can miss a name or place |
| G1 Evaluation on the 300 samples, cost per rescue | Done | [docs/EVAL_AI.md](docs/EVAL_AI.md): action 100% of 274 on 25 December (not held out; not re-run since). Cost estimate ₹0.92, [NOTE.md](NOTE.md) |
| G2 Per brand: tone, allowed actions, languages | Done | [config/brands.yaml](config/brands.yaml), [tests/test_brand_config.py](tests/test_brand_config.py). The 10 pilot brands keep everything. Limits the agent, not the desk. The second tone's Tamil line was reviewed on 27 December. Tested offline only |
| Bonus: pincode serviceability check | Done | Seen live on 26 December |
| Bonus: replies in Hindi and Tamil script | Done | Seen live on 26 December |
| Bonus: outbound voice call | Not done | |

Documents: [ARCHITECTURE.md](ARCHITECTURE.md), [note to the client](NOTE.md), [walkthrough](docs/WALKTHROUGH.md),
[demo](docs/DEMO.md), [design notes](docs/architecture), [build log](docs/BUILD_LOG.md).

## Set up from a clean copy
Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 24.

    git clone https://github.com/kingsleyjudewin/Dellivery-NDR-Rescue-.git && cd Dellivery-NDR-Rescue-
    docker compose up -d --wait                       # PostgreSQL on port 5433
    cp .env.example .env                              # then fill in the values below
    (cd web && npm ci && npm run build)
    uv run --env-file .env uvicorn app.main:app       # http://127.0.0.1:8000/desk

`.env` must have `LLM_API_KEY` (a free Gemini key), `ENCRYPTION_KEY` (the command to make one is in the file),
`PII_PEPPER` and `DESK_CONTACT`. For the desk console also set `TMS_API_KEY` (a sandbox key), `DESK_PASSWORD` and
`COOKIE_SECRET`; `REVIEWER_PASSWORD` is optional. Set `EVAL_ENDPOINTS_ENABLED=true` for the evaluation endpoints.

Demo data (writes to sandbox NDRs of its own tenant): `uv run python scripts/seed_demo.py`, then `--serve`.
Deploying at ₹0: [docs/DEPLOY.md](docs/DEPLOY.md).

## Test
    uv run pytest
    uv run python docs/architecture/checks/check_docs.py
    uv run python docs/architecture/checks/check_schema.py <url of an empty database>
    uv run python scripts/eval_live.py [--url https://...]   # real model and sandbox
    uv run python scripts/eval_hard.py                        # real model

GitHub Actions runs the offline tests on every push, with no secrets; the private sample file is not in the
repository, so its tests are skipped there. `/healthz` shows the deployed commit.

## AI usage log
**In the product:** Gemini `gemini-3.1-flash-lite`, then Groq if a key is set, labels each message (intent, day,
slot, language). It writes no replies and decides nothing.

**To build it:** Claude Code (Anthropic), a coding agent.
| It did | I decided or checked | It got wrong |
|---|---|---|
| Architecture documents checked, then the code and tests | The scope, ₹0 cost, no voice | A returned shipment could still be booked; a new address kept the old city |
| Ran the app, the browser checks and the live sandbox checks | Deployed on Render, typed the desk password, set the pinger | Fifty silent cases stopped all new contact; several ways of saying "stop" were missed |
| Audited its own work adversarially and fixed the findings | Approved each push; set the desk contact and reviewer login | Design documents still said nothing was built; documents described the desk contact wrongly |
| Wrote the documents | Had a native speaker review the Tamil replies | Claimed a review by a separate agent that had not happened (removed); a 4-digit pincode was saved as an address line; its new brand file was first left out of the Docker image |

Each fault and its fix, with commit ids: [docs/BUILD_LOG.md](docs/BUILD_LOG.md).

## Architecture
1. One Python app (FastAPI) serves the API, the desk console (React) and the customer chat page.
2. PostgreSQL holds 8 tables; constraints, not only code, stop duplicate open cases and live bookings.
3. A privacy gate keeps phone numbers and addresses away from the model; addresses are parsed locally.
4. One model call per message returns labels only (Gemini, then Groq if a key is set, then a word list).
5. Fixed rules (`app/agent/rules.py`) decide what happens; replies are approved wording.
6. Only `app/cases/store.py` changes a case's stage, owner or outcome.
7. Each TMS write is saved first, sent with a stable key, then read back.
8. A rate limiter keeps each TMS key under its limit, with places reserved for customers' writes.
9. A worker in the same process retries writes, sends one reminder, hands silent cases to the desk and purges.
   Every 20 minutes, even when idle, it reads new NDRs; known ids are held in memory so an empty read costs no database query.
10. One instance. The desk takes over by changing the case owner; the agent then stays silent.

Diagram, data model and trade-offs: [ARCHITECTURE.md](ARCHITECTURE.md).

## Results
Each line is a separate run; do not add them up.

**27 December 2026, 00:33 to 00:40 IST** (deployed `ffd6dfd`, confirmed by `/healthz`; real browser, live sandbox
and model; TMS read after each write; 4 customer messages needed the model, at most 8 AI calls)
| Test | Result |
|---|---|
| Signed out, following this README: sign in, filter, open a case and its chat, send, take over, reply, hand back | PASS: the desk reply showed in the chat; the agent stayed silent while the case was held |
| Same case after hand back: a day, then `yes` | PASS: one booking in the TMS; case closed |
| Evaluation endpoints (spare sandbox key): full booking in Hinglish | PASS: one booking, only after the yes |
| Sunday request, on a Sunday | PASS: Monday offered; booked only after the yes |
| 5-digit pincode, then a correct one | PASS: refused and named, nothing changed; then one address change |
| Address in Tamil | PASS: read back in Tamil; one address change after the yes |
| Architecture diagram on GitHub and every link in this README, signed out | PASS |

Seen live for the first time on 27 December: the reviewer's chat and reply, and the Sunday and short-pincode
replies. Still offline only: log and prompt masking changes, per-brand settings, the chat page's message limit,
"Close case" by the reviewer, and the reviewed Tamil Sunday line.

**25 December 2026** (app run locally, live sandbox and model unless said)
| Run | Result | Report |
|---|---|---|
| 37 conversations through the evaluation endpoints | 34 passed; 29 TMS writes verified | `docs/EVAL_LIVE.md` |
| Gold set, real model, simulated TMS (not held out) | Action 100% of 274, no wrong write | `docs/EVAL_AI.md` |
| Word list only, simulated TMS | Action 91.2%, no wrong write | `docs/EVAL_BACKUP.md` |
| Hard set, first score, simulated TMS | 54 of 60; 3 failures scored as wrong writes, one of them a scoring mismatch | `docs/EVAL_HARD_FIRST.md` |
| Hard set, backup model only, after fixes | 47 of 60; 2 wrong writes | `docs/EVAL_HARD_GROQ.md` |

On 26 December, on Gemini with a simulated TMS: **6 earlier failures retested: 5 pass**, 1 not run (the model timed out twice).
12 earlier passes retested: all pass. No wrong write. This is not a new score out of 60 (`docs/EVAL_HARD_RETEST.md`).

**26 December 2026** (the deployed app, real browser, live sandbox; 14 free-text messages)
| Test | Result |
|---|---|
| While the sandbox refused all writes (about 16:30 until between 16:52 and 17:01 IST) | Customers heard "noted, will confirm shortly", never "booked"; replies took about 70 s |
| Booking, address, payment and STOP saved during the outage | All arrived after it, each exactly once |
| New booking, address, online payment, return, STOP on a separate key | PASS, one change each in the TMS |
| Takeover, second operator refused, silence, hand back | PASS |
| Inbox filters, analytics counts, phone width, sign out | PASS |
| Worker contacting new failures after the fix (when two brands were set) | PASS: 50 new cases, those two brands only |
| Two-browser live test at 17:17 to 17:31, on the build of `c4bfd77`: booking, takeover, wrong pincode, discount then return, abuse, STOP, refresh and double click | Customer side: 14 steps passed, 1 failed (no desk contact details in the polite close). Screenshots `docs/evidence/e2e-*` |

**26 December 2026, evening** (deployed `8715d0e`, spare sandbox keys, TMS read after each; at most 9 AI calls)
| Test | Result |
|---|---|
| Booking, then "what time?" and "thanks" | PASS: one booking, one reply to "thanks", no question |
| New address in another city, then a day | PASS: city read back and saved; one booking |
| Address and "tomorrow evening" in one message | PASS: both done in order, each with its own yes |
| Opt-out without the word STOP; "stop wasting my time" | PASS: opted out then silence; the second was not opted out |
| Plain booking through the evaluation endpoint | PASS: in the TMS on the first read after the reply |
| Returned shipment | PASS: nothing booked |
| Desk "Check TMS again" on a normal case | PASS: refused, nothing changed |
| Brand filter; inbox and case page on a desktop | PASS; phone width was checked on a local build only |

**26 December 2026, night** (deployed `740ee6b`, confirmed by `/healthz`; spare sandbox key, TMS read after each; at most 4 AI calls)
| Test | Result |
|---|---|
| Evaluation endpoints: booking with a follow-up question | PASS: one booking; the follow-up restated it |
| Address change, online payment, return | PASS: one change each in the TMS, each only after a yes |
| STOP, then another message | PASS: opted out, then silence |
| Desk: take over, a customer message, hand back | PASS: the agent stayed silent while the desk held the case |
| Repository, linked documents and pictures, signed out | PASS |
| New failure with no desk page open and no calls from us (only the pinger) | PASS: created 22:25:00, messaged 22:32:09 IST, 7 minutes. One trial |

Offline, without any model (27 December): 774 tests pass; gold set 237 of 274 and hard set 31 of 60, with no wrong write.
The live results above are for the commits named with them; `/healthz` shows what is deployed now. Never seen live: the
last-24-hours-first order, the limit of 10 places for older failures, and "Release".

The expired-booking rule of `c4bfd77` is tested against a simulated TMS only. Also not tested live: a desk screen
showing an unanswered write, and an expired desk session.

## Browser voice call (off by default)
The desk can ring the customer's open chat page. It is a browser voice call through Sarvam, not a phone call: one per
order, 3 minutes, 10 a day. Our rules answer each turn, as in the chat, and a booking still needs a clear yes. The
words used are the ones Sarvam's speech-to-text reports to the chat page; the voice agent's own account of them is only
compared, and a disagreement or nothing heard means it asks again. Address cases are never called.
If two turns in a row cannot be used, it points to the chat and ends the call. On a call, "stop calling me" (English
only) is answered with "Should we stop contacting you?", and only a yes opts out.

- **What Sarvam receives:** the customer's voice and whatever they say, the replies spoken to them, a random id and a
  short-lived call reference. Our replies are checked first, so we send no name, address, phone number or AWB.
- **Recordings:** Sarvam keeps call data for its workspace retention period. We found no switch that turns recording
  off. Sarvam's documents say data is kept indefinitely until a workspace owner sets a period, and that zero retention
  is not offered for voice agents. Anything a customer says aloud is covered, even if they were asked to type it.
- Set `VOICE_ENABLED` and the values listed with it in `.env.example`.

## Limits
- **No real WhatsApp or SMS messages.** A web chat page only.
- **A booked rescue is not a confirmed delivery.** The TMS reports no delivery, so there are no delivery or RTO figures.
- **Some names and places can still reach the AI:** those with no clue word ("ramesh will take it") and some Hindi or
  Tamil locality names. Masking works by patterns (`docs/architecture/05_AGENT.md`).
- **Hindi and Hinglish are not reviewed by a native speaker**, neither replies nor recognised words. Tamil was,
  on 26 and 27 December.
- **"Release" for a stuck TMS change is tested offline only.**
- Free AI: 15 requests a minute, 500 a day, frequent timeouts; a word list then handles simple replies.
- Free hosting sleeps. New NDRs are read while idle only if a pinger keeps the server awake; contact also needs a
  free place under 50 and a working TMS. Contact brings reminders, which wake the free database more often.
- Failures over a day old use at most 10 of the 50 places (`BACKLOG_MAX_CASES`), so an old backlog clears slowly.
  Silent cases still go to the desk: about 160 old ones a day, plus the new failures.
- A city is proposed from the pincode only for 11 large cities; otherwise the customer is asked.
- An unusual way of asking to stop can be missed. Reply STOP always works.
- While the TMS is failing, a confirmation can take about 70 s. An unsent write goes to the desk after 30 minutes.
- Signing out removes the browser's cookie; a copied cookie still works until it expires (12 hours).
- Angry customers are given one contact, a public email set in `DESK_CONTACT`; no one is paged.
- TMS limit of 30 calls a minute per key: in a burst, some bookings are confirmed later.
- One shared desk password, and one public reviewer login. No per-person accounts. One instance only.
- Anyone using the public reviewer login can write as a case's customer or as its desk, which can change that
  sandbox shipment, and can close a case. The chat link lasts 12 hours.
- After a customer books, the desk's Shipment card can show the earlier TMS status for up to a minute.
- The chat page's limit of 20 messages is per order and resets when the server restarts. Many orders together can
  still use up the free AI's 500 requests a day; the evaluation endpoints are not limited this way.
