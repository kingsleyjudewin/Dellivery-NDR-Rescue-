-- Dellivery Rescue: PostgreSQL schema. This file is the source of truth for storage.
-- Tested on PostgreSQL by docs/architecture/checks/check_schema.py
BEGIN;

-- One row per TMS API key. The evaluator brings its own key; each key has its own data and rate limit.
CREATE TABLE tenants (
  id              text PRIMARY KEY,                 -- sha256(tms key), hex
  label           text NOT NULL,                    -- 'desk' or 'eval'
  tms_key_enc     bytea,                            -- Fernet ciphertext; NULL once expired
  key_expires_at  timestamptz,                      -- NULL for the desk key (it lives in the environment)
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (label IN ('desk','eval'))
);

-- Snapshot of an NDR as the TMS last reported it. A cache, never the authority.
CREATE TABLE ndrs (
  tenant_id       text NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  ndr_id          text NOT NULL,
  awb             text NOT NULL,
  brand           text NOT NULL,
  reason_code     text NOT NULL,                    -- no CHECK: an unknown code must be stored, then sent to the desk
  courier_remark  text,
  attempt_no      int,
  attempted_at    timestamptz NOT NULL,
  cod_amount      numeric(10,2),
  item_name       text,
  preferred_language text,
  city            text,
  pincode         text,
  pii_enc         bytea,                            -- Fernet: {"name","phone","line1"}; NULL after purge
  phone_hash      text NOT NULL,                    -- HMAC-SHA256(PII_PEPPER, phone)
  fetched_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, ndr_id)                   -- repeated events collapse here
);
CREATE INDEX ndrs_by_awb ON ndrs (tenant_id, awb, attempted_at DESC);   -- Q1: latest NDR for an AWB

-- The recovery case and its conversation (always one to one, so one table).
CREATE TABLE cases (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),   -- this is conversation_id in the API
  tenant_id       text NOT NULL,
  ndr_id          text NOT NULL,
  awb             text NOT NULL,
  previous_case_id uuid,                            -- set when a later request follows a closed case
  stage           text NOT NULL DEFAULT 'new',
  owner           text NOT NULL DEFAULT 'agent',
  operator        text,                             -- NULL with owner='human' means "waiting in the desk queue"
  handoff_reason  text,
  language        text NOT NULL,
  draft           jsonb NOT NULL DEFAULT '{}',      -- action being collected; holds an address only until the case closes
  decision_no     int  NOT NULL DEFAULT 0,          -- +1 on each customer confirmation
  unclear_count   int  NOT NULL DEFAULT 0,
  outcome         text,
  version         int  NOT NULL DEFAULT 0,          -- +1 on every ownership or stage change
  busy_token      uuid,                             -- processing lease
  busy_until      timestamptz,
  contacted_at    timestamptz,
  last_customer_at timestamptz,
  next_action_at  timestamptz,                      -- reminder or handoff time
  reminders_sent  int NOT NULL DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now(),
  closed_at       timestamptz,
  FOREIGN KEY (tenant_id, ndr_id) REFERENCES ndrs(tenant_id, ndr_id) ON DELETE CASCADE,
  UNIQUE (id, tenant_id, ndr_id),
  FOREIGN KEY (previous_case_id, tenant_id, ndr_id) REFERENCES cases(id, tenant_id, ndr_id),  -- same tenant, same NDR
  CHECK (previous_case_id <> id),
  CHECK (stage IN ('new','awaiting_customer','awaiting_confirmation','executing','closed')),
  CHECK (owner IN ('agent','human')),
  CHECK (language IN ('en','hi','hinglish','ta')),
  CHECK (reminders_sent <= 1),
  CHECK (outcome IS NULL OR outcome IN ('reattempt','address','prepaid','rto','opted_out',
                                        'closed_politely','closed_by_desk','superseded')),
  CHECK ((stage = 'closed') = (outcome IS NOT NULL)),
  CHECK ((stage = 'closed') = (closed_at IS NOT NULL))
);
CREATE UNIQUE INDEX cases_one_open ON cases (tenant_id, ndr_id) WHERE stage <> 'closed';
CREATE INDEX cases_due   ON cases (next_action_at) WHERE stage <> 'closed' AND owner = 'agent' AND next_action_at IS NOT NULL; -- Q3
CREATE INDEX cases_queue ON cases (tenant_id, owner, created_at) WHERE stage <> 'closed';                                      -- Q2, Q4
CREATE INDEX cases_by_awb ON cases (tenant_id, awb);                                                                          -- console search

CREATE TABLE messages (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  case_id     uuid NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  sender      text NOT NULL CHECK (sender IN ('customer','agent','operator')),
  body        text NOT NULL,
  template    text,                                 -- which approved wording produced it
  understanding jsonb,                              -- validated LLM or local result, customer messages only
  client_id   text,                                 -- optional id from the chat page; blocks double submits
  reply_to    bigint REFERENCES messages(id) ON DELETE CASCADE,  -- the customer message an agent reply answers
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_by_case ON messages (case_id, id);
CREATE UNIQUE INDEX messages_client_once ON messages (case_id, client_id) WHERE client_id IS NOT NULL;

-- Durable record of every TMS write. Doubles as the outbox and work list for the background loop.
CREATE TABLE tms_writes (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id       text NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  case_id         uuid NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  ndr_id          text NOT NULL,
  awb             text NOT NULL,
  action          text NOT NULL CHECK (action IN ('reattempt','address','prepaid','rto','opt_out')),
  decision_no     int  NOT NULL,
  body            jsonb NOT NULL,                   -- exact request body; address bodies are cleared at purge
  idempotency_key text NOT NULL UNIQUE,
  confirmed_by    text NOT NULL,                    -- 'customer' or 'operator:<name>'
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','unknown','acknowledged','verified','rejected','manual_review')),
  attempts        int  NOT NULL DEFAULT 0,
  next_try_at     timestamptz NOT NULL DEFAULT now(),
  last_http_status int,
  last_error      text,
  evidence        jsonb,                            -- what the read-back showed, no PII
  replaced_at     timestamptz,                      -- the customer later confirmed a different booking (A1 is false)
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, action, decision_no),
  CHECK (replaced_at IS NULL OR status IN ('acknowledged','verified'))  -- an unsettled write is never set aside
);
-- The double-booking guard: at most one live re-attempt per NDR, whatever the code does.
CREATE UNIQUE INDEX one_live_reattempt ON tms_writes (tenant_id, ndr_id)
  WHERE action = 'reattempt' AND status <> 'rejected' AND replaced_at IS NULL;
CREATE INDEX tms_writes_due ON tms_writes (next_try_at) WHERE status IN ('pending','unknown','acknowledged');  -- Q5

-- Append-only timeline.
CREATE TABLE events (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  case_id     uuid NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  type        text NOT NULL,
  actor       text NOT NULL,                        -- 'agent', 'system', 'customer', 'operator:<name>'
  detail      jsonb NOT NULL DEFAULT '{}',          -- never phone, address or key
  request_id  text,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_by_case ON events (case_id, id);                                                            -- Q6
CREATE FUNCTION events_no_update() RETURNS trigger LANGUAGE plpgsql AS
  $$ BEGIN RAISE EXCEPTION 'events are append-only'; END $$;
CREATE TRIGGER events_append_only BEFORE UPDATE ON events FOR EACH ROW EXECUTE FUNCTION events_no_update();

-- No foreign key and no purge: an opt-out outlives every other record.
CREATE TABLE opt_outs (
  tenant_id   text NOT NULL,
  phone_hash  text NOT NULL,                        -- for eval tenants 'awb:<awb>': test NDRs share one phone
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, phone_hash)
);

-- Cost and quality of AI calls. Stores the masked text only.
CREATE TABLE llm_calls (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  case_id       uuid REFERENCES cases(id) ON DELETE CASCADE,
  model         text NOT NULL,
  prompt_version text NOT NULL,
  masked_input  text NOT NULL,
  ok            boolean NOT NULL,
  error         text,
  input_tokens  int, output_tokens int, latency_ms int,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX llm_calls_by_case ON llm_calls (case_id);

COMMIT;
