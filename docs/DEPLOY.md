# Deploy: the steps only you can do

Nothing has been pushed or deployed. The image was built and its health check run on this machine only.

## Before you start
1. **Create a new Gemini API key** and delete the old one, which was pasted into a chat. The free tier is
   accepted for the hackathon; it allows 15 model requests a minute.
2. Make two secrets and keep them somewhere safe. Changing them later makes stored data unreadable.
   ```bash
   uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # ENCRYPTION_KEY
   uv run python -c "import secrets; print(secrets.token_hex(24))"                                    # PII_PEPPER
   ```
3. Decide the `DESK_CONTACT` text that customers see, such as a phone number or email address (U5).

## Deploy
4. Create an empty **private** GitHub repository, then:
   ```bash
   git remote add origin <your repository URL>
   git push -u origin main
   ```
5. In Render: **New > Blueprint**, choose the repository. It reads `render.yaml`.
6. **Read the two prices Render shows before you confirm.** On 25 December 2026 the plan was about $7 a month
   for the web service and $6 for the database (09). Both cost money from the moment they are created.
7. Enter `LLM_API_KEY`, `ENCRYPTION_KEY`, `PII_PEPPER`, `DESK_CONTACT`, `TMS_API_KEY` (the desk's sandbox key) and
   `DESK_PASSWORD` (long and new) when asked. Render generates `COOKIE_SECRET`.
   The worker starts contacting that key's open NDRs, up to `MAX_OPEN_CASES` at once. Set `WORKER_ENABLED` to
   `false` to stop it.
8. The tables are created at first start. Do not run `schema.sql` by hand.

## Check it
9. Health:
   ```bash
   curl https://<service>.onrender.com/healthz          # {"ok":true,"worker_last_run":"<a recent time>"}
   ```
10. One conversation, with a sandbox key and an AWB that has a delivery failure:
    ```bash
    curl -s https://<service>.onrender.com/api/eval/conversations -d '{"awb":"<AWB>","tms_api_key":"<key>"}'
    curl -s https://<service>.onrender.com/api/eval/conversations/<conversation_id>/messages -d '{"text":"tomorrow evening"}'
    curl -s https://<service>.onrender.com/api/eval/conversations/<conversation_id>/messages -d '{"text":"yes"}'
    ```
    The key lands in your shell history; clear it afterwards.

## Later
- Each new version: push, then **Manual Deploy** in Render (automatic deploys are off).
- Before any schema change, `pg_dump` the database. There are no migration files yet: the schema is only
  applied to an empty database.
- Run **one** instance. The TMS rate limiter and the request limit are in memory.
- The console is at `/desk`. Sign in with your name and `DESK_PASSWORD`.
