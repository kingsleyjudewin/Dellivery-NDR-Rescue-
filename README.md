# Dellivery Rescue

A web app that recovers failed deliveries by chat, in English, Hindi, Hinglish and Tamil, tested on the Dellivery TMS sandbox.

**Live link:** <https://dellivery-rescue.onrender.com> (a sleeping free server takes about a minute to wake)

## Setup
Install Docker, [uv](https://docs.astral.sh/uv/) and Node 24. Then:

    git clone https://github.com/kingsleyjudewin/Dellivery-NDR-Rescue-.git && cd Dellivery-NDR-Rescue-
    docker compose up -d --wait                       # PostgreSQL on port 5433
    cp .env.example .env                              # fill in the "needed" settings in the table below
    (cd web && npm ci && npm run build)
    uv run --env-file .env uvicorn app.main:app       # http://127.0.0.1:8000/desk

Run the tests (the database from step 2 must be running):

    uv run pytest

Demo data on your own machine: `uv run python scripts/seed_demo.py --serve`.

Deploy at no cost (Neon, Render and cron-job.org, all free):
1. Neon: a Postgres 16 project. Copy the connection string with pooling **off** (no `-pooler`). The app creates the tables.
2. Get a Gemini key, and make `ENCRYPTION_KEY` and `PII_PEPPER` as `.env.example` shows. Keep them: new ones make stored data unreadable.
3. Render: **New > Blueprint** on this repository. It reads `render.yaml` and makes one free web service.
4. Enter `DATABASE_URL`, `LLM_API_KEY`, `ENCRYPTION_KEY`, `PII_PEPPER`, `DESK_CONTACT`, `TMS_API_KEY` and `DESK_PASSWORD`. Once live, check `/healthz`; the worker then contacts that key's failed deliveries.
5. cron-job.org: call `https://<service>.onrender.com/ping` every 10 minutes, so the free server stays awake.
6. New version: push, then **Manual Deploy**. There are no migrations, so export data before a schema change. Run one instance.

Try the evaluation endpoints with a sandbox key of your own (set `KEY`, `AWB` and `ID` from the replies):

    APP=https://dellivery-rescue.onrender.com TMS=https://d2fx6o52qv8n2b.cloudfront.net
    curl -X POST $TMS/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"try"}'
    curl "$TMS/v1/ndr?status=open" -H "authorization: Bearer $KEY"
    curl -X POST $APP/api/eval/conversations -H 'content-type: application/json' -d "{\"awb\":\"$AWB\",\"tms_api_key\":\"$KEY\"}"
    curl -X POST $APP/api/eval/conversations/$ID/messages -H 'content-type: application/json' -d '{"text":"kal shaam ko aa jao"}'

## .env.example
Copy `.env.example` to `.env`. Never commit `.env`.

| Setting | Needed or optional | What it is for |
|---|---|---|
| `DATABASE_URL` | needed | PostgreSQL; the value in the file works with the setup above |
| `LLM_API_KEY` | needed | Gemini key; labels what a message means |
| `ENCRYPTION_KEY` | needed | Encrypts customer data; the file shows how to make one |
| `PII_PEPPER` | needed | Any long random text; used to hash phone numbers |
| `DESK_CONTACT` | needed | What customers are told to contact |
| `TMS_API_KEY` | needed for the desk | A TMS sandbox key; the desk shows its orders |
| `DESK_PASSWORD` | needed for the desk | Desk sign-in |
| `COOKIE_SECRET` | needed for the desk | Any long random text; signs cookies and chat links |
| `REVIEWER_PASSWORD` | optional | Second sign-in with fewer rights; off when empty |
| `GROQ_API_KEY` | optional | Second model, used when Gemini fails |
| `EVAL_ENDPOINTS_ENABLED` | optional, default `false` | The evaluation endpoints |
| `WORKER_ENABLED` | optional, default `false` | Contacts new failed deliveries and sends reminders |
| `PILOT_BRANDS` | optional | Brands to contact; empty means all |
| `MAX_OPEN_CASES` | optional, default `50` | Cases the agent holds at once |
| `BACKLOG_MAX_CASES` | optional, default `10` | Of those, how many may be over a day old |
| `QUIET_HOURS` | optional | Hours with no new messages, such as `21-9` |
| `HOOK_SECRET` | optional | Turns on the TMS webhook |
| `VOICE_ENABLED` | voice only, default `false` | Turns on the browser voice call; the desk must be on |
| `SARVAM_API_KEY` | voice only | Sarvam key; stays on the server |
| `VOICE_TOOL_TOKEN` | voice only | The token Sarvam's agent sends to the app |
| `SARVAM_ORG_ID` | voice only | Sarvam organisation |
| `SARVAM_WORKSPACE_ID` | voice only | Sarvam workspace |
| `SARVAM_APP_ID` | voice only | Sarvam agent |
| `SARVAM_APP_VERSION` | voice only, optional | Agent version; empty means the latest |

## Test logins
- Live: <https://dellivery-rescue.onrender.com>. Desk: <https://dellivery-rescue.onrender.com/desk>. Type any name except `reviewer`, and the password `judge-dellivery-2026`. This login is meant to be public.
- Can: view, filter, take over a case, open the customer's chat, start a browser voice call, and on a case it holds reply, hand back and close.
- Cannot: change a booking, address or payment from the desk, check or release a TMS write, or see phone numbers.

Try it:
1. In the desk window open **Shipments**, then **Waiting**, then a "Not reachable" case. On the Shipment card, open **Customer chat** in a second window.
2. As the customer, send `tomorrow evening`. Do not answer the question yet.
3. In the desk window click **Take over**, type a reply and click **Send**. It shows in the chat. Then click **Hand back to agent**.

## Feature status
| Feature | Status | Proof |
|---|---|---|
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md) |
| M2 TMS client: retries, backoff, rate limit, pages, no double writes | Done | [tests/test_writer.py](tests/test_writer.py) (100 lost responses, 100 bookings), [tests/test_tms_client.py](tests/test_tms_client.py) |
| M3 Conversation per failure reason, in the customer's language, one reminder | Done | [results/EVAL_LIVE.md](results/EVAL_LIVE.md) (34 of 37), [tests/test_worker.py](tests/test_worker.py) (reminder, offline only) |
| M4 Outcomes written to the TMS; timeline per shipment | Done | [tests/test_service.py](tests/test_service.py), [results/EVAL_RUNS.md](results/EVAL_RUNS.md) |
| M5 Console: list, filters, conversation, takeover, metrics | Done | [tests/test_desk_api.py](tests/test_desk_api.py), [screenshot](docs/evidence/analytics-desktop.jpg). Rates show from 30 contacted |
| M6 Personal data masked in prompts and logs; no offers; STOP | Partly | [tests/test_private.py](tests/test_private.py), [tests/test_log_masking.py](tests/test_log_masking.py). Masking can miss a name or place |
| G1 Evaluation on the 300 samples; cost per rescue | Done | [results/EVAL_AI.md](results/EVAL_AI.md): action 274 of 274, not held out, 25 December. Hard set: 54 of 60 on its first, unseen run, with 3 writes that did not match, one of them only a difference in digits ([report](results/EVAL_HARD_FIRST.md)). Cost: about ₹0.46 per contacted customer. Live cost per rescue, read from the console on 27 December: ₹15.5, high because sandbox customers rarely reply. ₹0.92 is an estimate that assumes half are rescued ([NOTE.md](NOTE.md)) |
| G2 Per brand: tone, allowed actions, languages | Done | [config/brands.yaml](config/brands.yaml), [tests/test_brand_config.py](tests/test_brand_config.py). Offline tests only |
| Bonus: voice (browser voice call, not a phone call) | Done | One Tamil booking on the live app: [results/EVAL_RUNS.md](results/EVAL_RUNS.md), [tests/test_voice.py](tests/test_voice.py) |
| Bonus: pincode serviceability check | Done | [results/EVAL_LIVE.md](results/EVAL_LIVE.md), scenario 13 (unserved pincode) |
| Bonus: replies in Hindi and Tamil script | Done | [results/EVAL_LIVE.md](results/EVAL_LIVE.md), [results/EVAL_RUNS.md](results/EVAL_RUNS.md) |

Limits that matter most ([full list](ARCHITECTURE.md#known-limits)):
- No real WhatsApp or SMS. Customers use a web chat page.
- A booked rescue is not a confirmed delivery. The TMS reports no delivery.
- Some names and places can still reach the AI.
- Hindi and Hinglish were not checked by a native speaker.
- Voice: 5 calls a day for all orders, 1 per order, none for address problems. To try it, click **Talk by voice** on a chat page.

## AI usage log
AI agents wrote most of the code. The coding tool was Claude Code (Anthropic). Faults and fixes: [results/BUILD_LOG.md](results/BUILD_LOG.md).

| Tool | Used for | What I checked or decided | What it got wrong |
|---|---|---|---|
| Claude Code | Design notes, code, tests | Scope, no cost, approval of pushes | A returned shipment could still be booked; a new address kept the old city |
| Claude Code | Browser and sandbox checks | Deployed on Render, typed the desk password | Several ways of saying "stop" were missed; 50 silent cases stopped all new contact |
| Claude Code | Audits of its own work, documents | I am a native Tamil speaker and checked the Tamil replies | A pincode of 4 or 8 digits was saved as an address line |
| Claude (chat) | First architecture and schema, step by step prompts, first draft of the replies, the 60 hard test messages | What to build, what to leave out, live tests | Expected one address in Hindi digits; asked for a review to be described before it had happened |

| Part of the product | Used for | What I checked or decided | What it got wrong |
|---|---|---|---|
| Gemini `gemini-3.1-flash-lite` | Labels intent, day, slot and language | It writes no replies and decides nothing | 5 of 9 calls passed the 6 second limit in one run |
| Groq `openai/gpt-oss-20b` | Second model when Gemini fails | Optional | Read "not my order, bring it tomorrow" as a return |
| Sarvam | Speech for the browser voice call | A booking needs a yes heard by the chat page | The reply field was first set up as plain text, so a call hung up; it was fixed. "Right" was not understood as yes |
