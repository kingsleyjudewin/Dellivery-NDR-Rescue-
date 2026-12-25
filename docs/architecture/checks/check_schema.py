"""Proves the database guarantees the architecture relies on.
Usage: python3 check_schema.py "postgresql://user@host/emptydb"   (needs: pip install "psycopg[binary]")"""
import sys, threading, uuid, pathlib, psycopg
from psycopg import errors as E
DSN = sys.argv[1]; res = []
def ok(name, cond): res.append(cond); print(("PASS " if cond else "FAIL ") + name)
def con(): return psycopg.connect(DSN, autocommit=True)
c = con(); c.execute((pathlib.Path(__file__).parent.parent / "schema.sql").read_text())
def fails(exc, sql, a=()):
    try: c.execute(sql, a); return False
    except exc: return True
c.execute("INSERT INTO tenants(id,label) VALUES('t','eval'),('t2','eval')")
def ndr(n, t="t"):
    c.execute("INSERT INTO ndrs(tenant_id,ndr_id,awb,brand,reason_code,attempted_at,phone_hash) VALUES(%s,%s,%s,'B','ADDRESS_ISSUE',now(),'h') ON CONFLICT DO NOTHING", (t, n, "A" + n))
def case(n, t="t"):
    ndr(n, t); return c.execute("INSERT INTO cases(tenant_id,ndr_id,awb,language) VALUES(%s,%s,%s,'en') RETURNING id", (t, n, "A" + n)).fetchone()[0]
W = "INSERT INTO tms_writes(tenant_id,case_id,ndr_id,awb,action,decision_no,body,idempotency_key,confirmed_by,status) VALUES('t',%s,%s,'A',%s,%s,'{}',%s,'customer',%s)"

a = case("1"); ndr("1")
ok("repeated NDR event is stored once", c.execute("SELECT count(*) FROM ndrs WHERE ndr_id='1'").fetchone()[0] == 1)
ok("second open case for one NDR is refused", fails(E.UniqueViolation, "INSERT INTO cases(tenant_id,ndr_id,awb,language) VALUES('t','1','A1','en')"))
ok("same NDR id under another TMS key is separate", bool(case("1", "t2")))

wins = []; bar = threading.Barrier(20)
def book(i):
    k = con(); bar.wait()
    try: k.execute(W, (a, "1", "reattempt", i, f"k{i}", "pending")); wins.append(i)
    except E.UniqueViolation: pass
T = [threading.Thread(target=book, args=(i,)) for i in range(20)]; [t.start() for t in T]; [t.join() for t in T]
ok("20 simultaneous bookings leave exactly one", len(wins) == 1)
for s in ("unknown", "acknowledged", "verified", "manual_review"):
    c.execute("UPDATE tms_writes SET status=%s WHERE case_id=%s", (s, a))
    ok(f"no new booking while one is {s}", fails(E.UniqueViolation, W, (a, "1", "reattempt", 99, "kx", "pending")))
c.execute("UPDATE tms_writes SET status='rejected' WHERE case_id=%s", (a,)); c.execute(W, (a, "1", "reattempt", 100, "ky", "pending"))
ok("a rejected booking can be corrected", True)

LEASE = "UPDATE cases SET busy_token=%s, busy_until=now()+interval '90 seconds' WHERE id=%s AND (busy_until IS NULL OR busy_until<now()) RETURNING version"
got = []; bar2 = threading.Barrier(20)
def lease():
    k = con(); tok = uuid.uuid4(); bar2.wait()
    if k.execute(LEASE, (tok, a)).fetchone(): got.append(tok)
T = [threading.Thread(target=lease) for _ in range(20)]; [t.start() for t in T]; [t.join() for t in T]
ok("20 simultaneous messages: one gets the lease", len(got) == 1)
c.execute("UPDATE cases SET busy_until=now()-interval '1 second' WHERE id=%s", (a,))
ok("an expired lease (crashed worker) can be taken", c.execute(LEASE, (uuid.uuid4(), a)).fetchone() is not None)

# Takeover against an in-flight agent reply, 200 races
SEND = """WITH g AS (SELECT id FROM cases WHERE id=%s AND owner='agent' AND version=%s FOR UPDATE)
INSERT INTO messages(case_id,sender,body) SELECT id,'agent','reply' FROM g RETURNING id"""
late = both = 0; sent = 0
x, y = con(), con()
for n in range(200):
    cid = case(f"r{n}"); b = threading.Barrier(2); r = {}
    def agent(): b.wait(); r["m"] = x.execute(SEND, (cid, 0)).fetchone()
    def human():
        b.wait()
        with y.transaction():
            y.execute("UPDATE cases SET owner='human',operator='f',version=version+1 WHERE id=%s", (cid,))
            r["seen"] = y.execute("SELECT count(*) FROM messages WHERE case_id=%s", (cid,)).fetchone()[0]
    p, q = threading.Thread(target=agent), threading.Thread(target=human); p.start(); q.start(); p.join(); q.join()
    sent += bool(r["m"])
    if c.execute("SELECT count(*) FROM messages WHERE case_id=%s", (cid,)).fetchone()[0] > r["seen"]: late += 1
ok(f"200 takeover races: no agent reply lands after takeover (agent won {sent}, desk won {200 - sent})", late == 0)

ok("two operators: only the first takeover wins", [c.execute("UPDATE cases SET operator=%s WHERE id=%s AND operator IS NULL RETURNING id", (o, a)).fetchone() is not None for o in ("asha", "ravi")] == [True, False])
ok("a closed case needs an outcome", fails(E.CheckViolation, "UPDATE cases SET stage='closed' WHERE id=%s", (a,)))
ok("a second reminder is refused", fails(E.CheckViolation, "UPDATE cases SET reminders_sent=2 WHERE id=%s", (a,)))
c.execute("INSERT INTO events(case_id,type,actor) VALUES(%s,'x','system')", (a,))
ok("timeline events cannot be edited", fails(E.RaiseException, "UPDATE events SET type='y'"))
c.execute("INSERT INTO messages(case_id,sender,body,client_id) VALUES(%s,'customer','hi','c1')", (a,))
ok("a double-submitted chat message is refused", fails(E.UniqueViolation, "INSERT INTO messages(case_id,sender,body,client_id) VALUES(%s,'customer','hi','c1')", (a,)))
# Takeover first, then the agent's send: the order the race above may never produce
cid = case("late"); c.execute("UPDATE cases SET owner='human',operator='f',version=version+1 WHERE id=%s", (cid,))
ok("a reply sent after takeover inserts nothing", c.execute(SEND, (cid, 0)).fetchone() is None)

# A later request on a closed case is a new, linked case
CLOSE = "UPDATE cases SET stage='closed',outcome=%s,closed_at=now(),version=version+1 WHERE id=%s"
LINK = "INSERT INTO cases(tenant_id,ndr_id,awb,language,previous_case_id,decision_no) VALUES(%s,%s,%s,'en',%s,%s) RETURNING id"
old = case("p1"); c.execute(W, (old, "p1", "address", 1, "key-p1", "verified")); c.execute(CLOSE, ("address", old))
snap = "SELECT stage,outcome,closed_at,version FROM cases WHERE id=%s"; before = c.execute(snap, (old,)).fetchone()
new = c.execute(LINK, ("t", "p1", "Ap1", old, 1)).fetchone()[0]
ok("a linked case leaves the closed case unchanged", c.execute(snap, (old,)).fetchone() == before and new != old)
other = case("p2"); c.execute(CLOSE, ("address", other)); c.execute(CLOSE, ("address", new)); ndr("p1", "t2")
ok("a link to another NDR's case is refused", fails(E.ForeignKeyViolation, LINK, ("t", "p1", "Ap1", other, 0)))
ok("a link to another tenant's case is refused", fails(E.ForeignKeyViolation, LINK, ("t2", "p1", "Ap1", old, 0)))
ok("an idempotency key cannot be reused by a linked case", fails(E.UniqueViolation, W, (new, "p1", "address", 2, "key-p1", "pending")))

# A changed booking: the old one is set aside on purpose, and only once it has settled
again_case = case("rb"); c.execute(W, (again_case, "rb", "reattempt", 1, "rb-1", "unknown"))
ok("an unsettled booking cannot be set aside", fails(E.CheckViolation, "UPDATE tms_writes SET replaced_at=now() WHERE idempotency_key='rb-1'"))
c.execute("UPDATE tms_writes SET status='verified' WHERE idempotency_key='rb-1'")
c.execute("UPDATE tms_writes SET replaced_at=now() WHERE idempotency_key='rb-1'"); c.execute(W, (again_case, "rb", "reattempt", 2, "rb-2", "pending"))
ok("a replaced booking allows one new one, and still only one", fails(E.UniqueViolation, W, (again_case, "rb", "reattempt", 3, "rb-3", "pending")))

# Opt-out: one transaction, and nothing about the sync can undo it
GUARD = """WITH g AS (SELECT c.id FROM cases c JOIN ndrs n USING (tenant_id, ndr_id) WHERE c.id=%s AND c.owner='agent' AND c.version=%s
  AND NOT EXISTS (SELECT 1 FROM opt_outs o WHERE o.tenant_id=c.tenant_id AND o.phone_hash=n.phone_hash) FOR UPDATE OF c)
INSERT INTO messages(case_id,sender,body) SELECT id,'agent','reply' FROM g RETURNING id"""
def opt_out(k, cid, phone, key, crash=False):
    with k.transaction():
        k.execute("INSERT INTO opt_outs VALUES('t',%s) ON CONFLICT DO NOTHING", (phone,))
        k.execute("UPDATE cases SET stage='closed',outcome='opted_out',closed_at=now(),version=version+1 WHERE id=%s", (cid,))
        k.execute("INSERT INTO events(case_id,type,actor) VALUES(%s,'opted_out','customer')", (cid,))
        k.execute(W, (cid, key, "opt_out", 1, key, "pending"))
        if crash: raise RuntimeError("crash before commit")
def phone_case(n):
    cid = case(n); c.execute("UPDATE ndrs SET phone_hash=%s WHERE tenant_id='t' AND ndr_id=%s", (n, n)); return cid
def state(cid, phone): return c.execute("SELECT (SELECT count(*) FROM opt_outs WHERE phone_hash=%s), stage, (SELECT count(*) FROM events WHERE case_id=%s), (SELECT count(*) FROM tms_writes WHERE case_id=%s) FROM cases WHERE id=%s", (phone, cid, cid, cid)).fetchone()
cid = phone_case("o1")
try: opt_out(c, cid, "o1", "o1", crash=True)
except RuntimeError: pass
ok("a failed opt-out transaction leaves no partial state", state(cid, "o1") == (0, "new", 0, 0))
opt_out(c, cid, "o1", "o1")
ok("opt-out commits suppression, closure, event and outbox together", state(cid, "o1") == (1, "closed", 1, 1))
c.execute("UPDATE tms_writes SET status='manual_review' WHERE case_id=%s", (cid,))
again = c.execute(LINK, ("t", "o1", "Ao1", cid, 0)).fetchone()[0]
ok("a failed opt-out sync does not re-enable messages", c.execute(GUARD, (again, 0)).fetchone() is None)
late = 0
for n in range(200):
    cid = phone_case(f"x{n}"); b = threading.Barrier(2); r = {}
    def agent(): b.wait(); x.execute(GUARD, (cid, 0))
    def stop():
        b.wait(); opt_out(y, cid, f"x{n}", f"x{n}")
        r["seen"] = y.execute("SELECT count(*) FROM messages WHERE case_id=%s", (cid,)).fetchone()[0]
    p, q = threading.Thread(target=agent), threading.Thread(target=stop); p.start(); q.start(); p.join(); q.join()
    late += c.execute("SELECT count(*) FROM messages WHERE case_id=%s", (cid,)).fetchone()[0] > r["seen"]
ok("200 opt-out races: no agent reply lands after opt-out", late == 0)
c.execute("DELETE FROM opt_outs")

c.execute("INSERT INTO opt_outs VALUES('t','h')"); c.execute("DELETE FROM tenants WHERE id='t'")
ok("opt-out survives deletion of all other data", c.execute("SELECT count(*) FROM opt_outs").fetchone()[0] == 1 and c.execute("SELECT count(*) FROM cases WHERE tenant_id='t'").fetchone()[0] == 0)

# Query plans at 20x the pilot volume (40,000 cases)
c.execute("INSERT INTO tenants(id,label) VALUES('v','desk')")
c.execute("INSERT INTO ndrs(tenant_id,ndr_id,awb,brand,reason_code,attempted_at,phone_hash) SELECT 'v','n'||i,'W'||i,'B','R',now(),'p'||i FROM generate_series(1,40000) i")
c.execute("INSERT INTO cases(tenant_id,ndr_id,awb,language,stage,outcome,closed_at,next_action_at) SELECT 'v','n'||i,'W'||i,'en',CASE WHEN i%20=0 THEN 'awaiting_customer' ELSE 'closed' END,CASE WHEN i%20=0 THEN NULL ELSE 'reattempt' END,CASE WHEN i%20=0 THEN NULL ELSE now() END,CASE WHEN i%20=0 THEN now()+(i||' seconds')::interval END FROM generate_series(1,40000) i")
c.execute("INSERT INTO messages(case_id,sender,body) SELECT id,'agent','m' FROM cases,generate_series(1,4)"); c.execute("INSERT INTO events(case_id,type,actor) SELECT id,'e','agent' FROM cases,generate_series(1,8)")
c.execute("ANALYZE"); cid = c.execute("SELECT id FROM cases WHERE tenant_id='v' LIMIT 1").fetchone()[0]
for name, sql, arg, idx in (("Q1 NDR by AWB", "SELECT * FROM ndrs WHERE tenant_id='v' AND awb='W777' ORDER BY attempted_at DESC LIMIT 1", (), "ndrs_by_awb"),
  ("Q2 open cases", "SELECT * FROM cases WHERE tenant_id='v' AND stage<>'closed' AND owner='agent' ORDER BY created_at LIMIT 50", (), "cases_queue"),
  ("Q3 due reminders", "SELECT id FROM cases WHERE stage<>'closed' AND owner='agent' AND next_action_at<=now() ORDER BY next_action_at LIMIT 20", (), "cases_due"),
  ("Q6 timeline", "SELECT * FROM events WHERE case_id=%s ORDER BY id", (cid,), "events_by_case")):
    plan = "\n".join(r[0] for r in c.execute("EXPLAIN ANALYZE " + sql, arg)); ms = plan.split("Execution Time: ")[1]
    ok(f"{name} uses {idx}, {ms}", idx in plan)
print(f"\n{sum(res)}/{len(res)} passed"); sys.exit(sum(res) != len(res))
