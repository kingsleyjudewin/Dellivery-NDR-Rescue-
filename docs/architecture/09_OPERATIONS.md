# 09 Security, performance, failures and hosting

## Threats
| Threat | Control | Remaining risk |
|---|---|---|
| Customer data reaches the LLM provider | Privacy gate; address-like text stays local, and during collection only clear non-address messages reach the LLM; paid tier before real customer data (the hackathon uses the free tier) | Redaction is not complete: see "Limits of redaction" in 05 |
| Prompt injection | LLM has no tools, returns fixed values, and never writes replies | Wrong intent, caught by confirmation |
| TMS key leak | Fernet encryption, deleted 7 days after last use, filtered from logs | Anyone with the environment secret can decrypt |
| Reading another tenant's case | Every query includes `tenant_id`; ids are random UUIDs | The eval contract has no login |
| Open eval endpoints | Environment flag, size cap, 60 requests per minute per address | Must be public during evaluation |
| Fake webhook | Secret path; data always fetched from the TMS | One wasted call |
| Desk access | Password, signed HttpOnly SameSite cookie, 12 hours | Shared password. Real accounts are needed before production |
| Message after opt-out | Opt-out closes the case transactionally; every send checks `opt_outs` | TMS may lag until the outbox succeeds |
| SQL injection | Parameters only | None known |
| Operator promises a discount | Not blocked; recorded with the operator's name | Desk training |

Personal data in the database is encrypted in the app: name, phone and address line. City, pincode and AWB are not. Logs pass through a filter that removes keys, phone numbers in any format (the privacy gate's function) and digit runs of 6 or more.

## Performance
Load is small: 2,000 NDRs, limited by the TMS at 30 calls a minute, not by this app.

| Part | Budget | Basis |
|---|---|---|
| App and database per message | 100 ms | Tested lookups run under 1 ms at 40,000 cases |
| LLM | 8 s, then 15 s | Median about 1 s; the slowest 5% exceeded 6 s |
| TMS call | 10 s limit | Measure with the probe |
| Reply, no failures | 5 s target | Check in the live test run |
| Reply, with failures | 70 s limit | `EVAL_BUDGET_SECONDS` |

Rules: one LLM call per message; reuse HTTP clients; no lock held during network calls; lists limited to 50. Do not add caching, queues or table virtualisation without a measurement.

## Monitoring
JSON logs carry `request_id`, `case_id` and `write_id`. The console shows a small health panel, and `/healthz` feeds the host's checks.

| Signal | Alert when |
|---|---|
| Unknown writes older than 10 minutes | Any |
| manual_review writes | Any |
| TMS 401 | Any |
| 429 responses | More than 5 in 10 minutes |
| LLM failures or invalid output | Over 5% in 15 minutes |
| Worker last run | Older than 10 minutes |

## Failures
| Failure | Detected by | Response | Recovery |
|---|---|---|---|
| Database down | Pool error | 503; nothing is sent to the TMS | Host restarts it; the client retries |
| LLM down or timed out | Exception | Retry once, then word-matching backup, else unclear; two in a row go to the desk | Automatic |
| Invalid LLM output | Pydantic | Retry once, then treat as unclear | Automatic |
| Opt-out sync fails | Write status | Customer stays suppressed; retry | Worker, then desk |
| TMS key refused | 401 | Stop writes for the tenant, alert | New key |
| TMS 429 | Status | Wait for Retry-After | Automatic |
| TMS 500 or timeout | Status, exception | unknown, retry the same request | Worker, then desk |
| Write worked, response lost | Same as timeout | Same key again, or read-back | Automatic |
| Duplicate NDR | Primary key | Ignored | None needed |
| Duplicate chat submit | `client_id` | Returns earlier replies | None needed |
| Repeated eval message | Cannot be detected; the contract has no id | Processed again; the booking guard holds | None needed |
| Crash or restart | Lease expiry, write rows | Worker settles the write and sends the reply | A message with no write and no reply goes to the desk at handoff time |
| Takeover during a reply | Owner and version check | Reply dropped | None needed |
| Takeover during a write | Write already sent | Write finishes; result shown to the operator | Operator informs the customer |
| Missing shipment | 404 | Eval 404; intake sends to desk | Desk |
| Unknown reason code | Rule table | Desk | Desk |

## Hosting
Total cost must be ₹0 (decision, 25 December 2026). This replaces the earlier choice of paid Render plans.

| Item | Choice | Price | Limit |
|---|---|---|---|
| App | Render free web service | ₹0 | Sleeps after 15 minutes without a request; 750 hours a month per workspace |
| Database | Neon free Postgres, **direct** connection string | ₹0 | 100 compute-hours a month; suspends after 5 idle minutes |
| Keep awake | A free pinger calling `GET /ping` every 10 minutes | ₹0 | `/ping` uses no database |
| LLM | Gemini free tier, then Groq free tier if a key is set | ₹0 | 15 requests a minute for Gemini |

So that the database can sleep, the worker ticks only for 10 minutes after the last request (other than `/ping` and
`/healthz`). After that it reads the TMS for new NDRs every 20 minutes, and uses the database only when one is new or a
reminder or write retry is due. **A new NDR is contacted with nobody using the app only if** the pinger keeps the free
host awake, a place is free under `MAX_OPEN_CASES`, and the TMS answers. Contacting brings reminders, which wake the
database, so the free database allowance is not guaranteed to last.

**LLM cost estimate:** 1,200 tokens in and 120 out is $0.00048, about ₹0.04 a message. Replace this with the figures in `llm_calls`.

### Settings
`DATABASE_URL`, `TMS_BASE_URL`, `TMS_API_KEY`, `LLM_API_KEY`, `LLM_MODEL`, `EVAL_ENDPOINTS_ENABLED`, `EVAL_BUDGET_SECONDS`, `GROQ_API_KEY`, `ENCRYPTION_KEY`, `PII_PEPPER`, `DESK_PASSWORD`, `REVIEWER_PASSWORD`, `COOKIE_SECRET`, `HOOK_SECRET`, `DESK_CONTACT`, `REMINDER_MINUTES`, `HANDOFF_MINUTES`, `WORKER_ENABLED`, `TMS_KEYS_DEDUPE`, `PILOT_BRANDS`, `MAX_OPEN_CASES`, `QUIET_HOURS`. The app refuses to start if a secret the eval endpoints need is missing, or `TMS_API_KEY` while the worker is on. The desk and chat are off until `DESK_PASSWORD` and `COOKIE_SECRET` are both set.

| Setting | Default | Meaning |
|---|---|---|
| `PILOT_BRANDS` | empty (all) | Comma-separated brands the worker contacts |
| `BACKLOG_MAX_CASES` | 10 | Places of `MAX_OPEN_CASES` that failures over 24 hours old may use |
| `MAX_OPEN_CASES` | 50 | Most open cases the agent holds at once. Cases handed to the desk do not count, so silent customers never stop new contact |
| `QUIET_HOURS` | off | For example `21-9` (IST): no first messages or reminders. **A question for the client**: the brief sets no hours, and its 30-minute target conflicts with any |

### Deploy order
1. Create the database and run `schema.sql`. Later changes are numbered SQL files, run once at start under an advisory lock.
2. Set the variables and deploy with `WORKER_ENABLED=false`.
3. Check `/healthz`, then run one eval conversation.
4. Turn the worker on.

**Environments:** local with Postgres and the fake TMS; live with the sandbox. There is no staging. **Rollback:** redeploy the previous build; migrations only add. **Backup:** `pg_dump` before submission and before each migration.
