# Deploy at ₹0: the steps only you can do

None of these needs a card. If any screen asks for payment, stop: something is set wrong.

## 1. Keys and secrets (keep them in a password manager)
1. **A new Gemini API key** at <https://aistudio.google.com/apikey>. Delete the old one, which was pasted into a chat.
2. **A new Groq key** (optional) at <https://console.groq.com/keys>. Delete the old one, which was pasted into a chat.
3. Two secrets. Changing them later makes stored data unreadable:
   ```bash
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # ENCRYPTION_KEY
   uv run python -c "import secrets; print(secrets.token_hex(24))"                                    # PII_PEPPER
   uv run python -c "import secrets; print(secrets.token_urlsafe(18))"                                # DESK_PASSWORD
   ```
4. `TMS_API_KEY`: the line of that name in your local `.env`.
5. `DESK_CONTACT`: what customers are told to contact, such as an email address.

## 2. Neon (database)
1. Sign up at <https://neon.com> on the **Free** plan.
2. **New project**: name `dellivery-rescue`, Postgres **16**, region **AWS Singapore (ap-southeast-1)**.
3. Press **Connect**, turn **Connection pooling OFF**, and copy the connection string. Its host name must **not**
   contain `-pooler`. The app refuses the pooled one.
4. Do not create tables. The app does it on its first start.

## 3. GitHub and Render (the app)
1. The code is on GitHub: `kingsleyjudewin/Dellivery-NDR-Rescue-` (public), branch `main`.
2. Sign up at <https://render.com>. **New > Blueprint**, choose that repository. It reads `render.yaml`.
3. The screen must show one **Free** web service and **no database**.
4. Enter the values when asked: `DATABASE_URL` (from Neon), `LLM_API_KEY`, `GROQ_API_KEY` (or leave it empty),
   `ENCRYPTION_KEY`, `PII_PEPPER`, `DESK_CONTACT`, `TMS_API_KEY`, `DESK_PASSWORD`.
   Render generates `COOKIE_SECRET` and `HOOK_SECRET`.
5. Wait for **Live**, then check:
   ```bash
   curl https://<service>.onrender.com/ping      # {"ok":true}
   curl https://<service>.onrender.com/healthz   # {"ok":true,"worker_last_run":"<a recent time>"}
   ```

The worker starts messaging the open NDRs of `TMS_API_KEY`, at most `MAX_OPEN_CASES` (50) held by the agent at once, on the web chat
only. Set `WORKER_ENABLED` to `false` to stop it.

## 4. Pinger (stops the free service sleeping)
1. Sign up at <https://cron-job.org> (free).
2. **Create cronjob**: URL `https://<service>.onrender.com/ping`, every **10 minutes**, method GET. Save.
3. After 20 minutes its history should show `200`.

## 5. Send back
Send the live URL. Keep `DESK_PASSWORD` to yourself: put it in your local `.env` as `LIVE_DESK_PASSWORD=...` so the
takeover check can sign in.

## Later
- Each new version: `git push`, then **Manual Deploy** in Render (automatic deploys are off).
- Before any schema change, export the data from Neon. There are no migration files: the schema is only applied to
  an empty database.
- Run **one** instance. The TMS rate limiter and the request limits are in memory.
- The console is at `/desk`. Sign in with your name and `DESK_PASSWORD`.
