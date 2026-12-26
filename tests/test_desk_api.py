import random
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.api import links
from tests.desk_world import KEY, conforms, desk_world, response_schema

ADDRESS = "Flat 4B, Rose Apartments, near City Park, 560038"


@pytest.fixture
def world(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        yield w


def check(response, path, method="get", status=200):
    assert response.status_code == status, response.text
    assert conforms(response.json(), response_schema(path, method)) == []
    return response.json()


def test_nothing_is_readable_or_changeable_without_signing_in(world):
    case = world.start()
    assert world.login(password="wrong").status_code == 401
    for response in (world.client.get("/api/desk/cases"), world.client.get(f"/api/desk/cases/{case}"),
                     world.client.get("/api/desk/metrics"), world.desk(case, "takeover"),
                     world.desk(case, "messages", {"text": "hi"}), world.desk(case, "close", {"note": "x"})):
        assert response.status_code == 401
    world.client.cookies.set("desk", "41736861.forged")
    assert world.client.get("/api/desk/cases").status_code == 401


def test_the_login_cookie_is_signed_http_only_and_limited(world):
    response = world.login()
    check(response, "/api/desk/login", "post")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=43200" in cookie


def test_logout_clears_the_cookie(world):
    world.login()
    assert world.client.get("/api/desk/cases").status_code == 200
    response = world.client.post("/api/desk/logout")
    check(response, "/api/desk/logout", "post")
    assert world.client.get("/api/desk/cases").status_code == 401


def test_an_expired_session_is_refused(world, monkeypatch):
    world.login()
    session = {"cookie": f"desk={world.client.cookies['desk']}"}
    world.client.cookies.clear()
    signed_in = time.time()
    for hours, expected in ((links.DESK_HOURS - 0.1, 200), (links.DESK_HOURS + 0.1, 401)):
        monkeypatch.setattr(links, "time", SimpleNamespace(time=lambda: signed_in + hours * 3600))
        assert world.client.get("/api/desk/cases", headers=session).status_code == expected


def test_the_desk_is_off_without_its_password(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch, DESK_PASSWORD="") as w:
        assert w.login().status_code == 404 and w.client.get("/api/desk/cases").status_code == 404


def test_inbox_views_filters_and_detail(world):
    waiting = world.start()
    human = world.start(attempt_no=2)
    world.say(human, "I want a person")
    booked = world.start()
    world.say(booked, "tomorrow evening", "yes")
    other_tenant = world.client.post("/api/eval/conversations", json={"awb": world.add(), "tms_api_key": KEY})
    assert other_tenant.status_code == 200
    world.login()

    def ids(**params):
        return [c["id"] for c in check(world.client.get("/api/desk/cases", params=params), "/api/desk/cases")["cases"]]

    assert ids()[0] == human  # second attempts first
    assert ids(view="needs_you") == [human] and ids(view="rescued") == [booked] == ids(view="closed")
    assert waiting in ids(view="waiting") and booked not in ids(view="waiting")
    assert ids(awb="AWB002") == [human] and ids(reason="ADDRESS_ISSUE") == [] and ids(brand="plum")[0] == human
    assert ids(**{"from": "2099-01-01"}) == []
    detail = check(world.client.get(f"/api/desk/cases/{booked}"), "/api/desk/cases/{id}")
    assert detail["shipment"]["next_attempt"]["slot"] == "evening" and detail["shipment"]["customer"] == "Test Customer"
    assert [w["status"] for w in detail["writes"]] == ["verified"]
    assert [m["understood"]["intent"] for m in detail["messages"] if m["sender"] == "customer"] == ["reschedule", "yes"]
    assert detail["chat_path"].startswith("/c/")


def test_cases_of_another_tenant_are_not_found(world):
    with __import__("psycopg").connect(world.url, autocommit=True) as conn:
        conn.execute("INSERT INTO tenants(id,label) VALUES ('other','eval')")
        conn.execute("INSERT INTO ndrs(tenant_id,ndr_id,awb,brand,reason_code,attempted_at,phone_hash)"
                     " VALUES ('other','1','X','B','CUSTOMER_REFUSED',now(),'h')")
        foreign = conn.execute("INSERT INTO cases(tenant_id,ndr_id,awb,language) VALUES ('other','1','X','en') RETURNING id").fetchone()[0]
    world.login()
    assert world.client.get(f"/api/desk/cases/{foreign}").status_code == 404
    assert world.desk(foreign, "takeover").status_code == 404
    assert check(world.client.get("/api/desk/cases"), "/api/desk/cases")["cases"] == []


def test_takeover_reply_action_close(world):
    case = world.start()
    world.login("Asha")
    assert world.desk(case, "messages", {"text": "hello"}).status_code == 409  # not taken over yet
    assert check(world.desk(case, "takeover"), "/api/desk/cases/{id}/takeover", "post")["operator"] == "Asha"
    assert world.desk(case, "takeover").status_code == 200  # again, by the same person
    check(world.desk(case, "messages", {"text": "Hello, this is Asha."}), "/api/desk/cases/{id}/messages", "post")
    assert world.say(case, "tomorrow evening") == []
    bad = world.desk(case, "actions", {"action": "reattempt", "date": "2020-01-01", "slot": "evening"})
    assert bad.status_code == 409
    tomorrow = world.client.get("/api/desk/cases/" + case).json()["shipment"]["read_at"][:10]
    from datetime import date, timedelta
    day = date.fromisoformat(tomorrow) + timedelta(days=1)
    day += timedelta(days=day.weekday() == 6)
    done = check(world.desk(case, "actions", {"action": "reattempt", "date": day.isoformat(), "slot": "evening"}),
                 "/api/desk/cases/{id}/actions", "post")
    assert done["status"] == "verified" and done["summary"].endswith("by Asha") and world.fake.booked("AWB001") == 1
    world.login("Ravi")
    for verb, body in (("messages", {"text": "x"}), ("actions", {"action": "rto"}), ("handback", None), ("close", {"note": "x"})):
        response = world.desk(case, verb, body)
        assert response.status_code == 409 and response.json()["error"]["message"] == "Asha is handling this case."
    taken = world.desk(case, "takeover")
    assert taken.status_code == 409 and "Asha" in taken.json()["error"]["message"]
    world.login("Asha")
    closed = check(world.desk(case, "close", {"note": "Booked on the phone, 9000000001"}), "/api/desk/cases/{id}/close", "post")
    assert (closed["stage"], closed["outcome"]) == ("closed", "reattempt")
    assert "9000000001" not in str(world.rows("SELECT detail FROM events"))


def test_address_action_checks_the_pincode_and_opt_out_blocks_replies(world):
    case = world.start()
    world.login()
    world.desk(case, "takeover")
    body = {"action": "address", "line1": "Flat 1", "landmark": "Park", "city": "Mumbai", "pincode": "560001"}
    assert world.desk(case, "actions", body).status_code == 409
    assert world.desk(case, "actions", body | {"pincode": "560038"}).json()["status"] == "verified"
    assert world.desk(case, "actions", {"action": "opt_out"}).json()["action"] == "opt_out"
    detail = world.client.get(f"/api/desk/cases/{case}").json()
    assert detail["opted_out"] and detail["stage"] == "closed"
    assert world.desk(case, "messages", {"text": "hi"}).status_code == 409


def test_hand_back_lets_the_agent_reply_again(world):
    case = world.start()
    world.login()
    world.desk(case, "takeover")
    check(world.desk(case, "handback"), "/api/desk/cases/{id}/handback", "post")
    assert world.say(case, "tomorrow evening")


def test_200_takeover_races_leave_no_agent_message_after_takeover(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch, delay=0.1) as w:
        cases = [w.start() for _ in range(200)]
        w.login()
        seen = {}

        def take(case):
            time.sleep(random.random() * 0.15)  # anywhere before, during or after the reply
            assert w.desk(case, "takeover").status_code == 200
            seen[case] = w.rows("SELECT coalesce(max(id),0) FROM messages WHERE case_id=%s AND sender='agent'", (case,))[0][0]

        def race(number):
            case = cases[number]
            with ThreadPoolExecutor(2) as pair:
                first = pair.submit(w.say, case, "tomorrow evening")
                pair.submit(take, case).result()
                first.result()

        with ThreadPoolExecutor(10) as pool:
            list(pool.map(race, range(200)))
        late = sum(w.rows("SELECT count(*) FROM messages WHERE case_id=%s AND sender='agent' AND id > %s", (c, seen[c]))[0][0]
                   for c in cases)
        replied = w.rows("SELECT count(DISTINCT case_id) FROM messages WHERE sender='agent' AND reply_to IS NOT NULL")[0][0]
        dropped = w.rows("SELECT count(*) FROM events WHERE type='reply_dropped'")[0][0]
        silent = 200 - replied
        print(f"\n200 races: {replied} replied before takeover, {silent} silent ({dropped} of them dropped mid-way), {late} late")
        assert late == 0 and replied > 0 and silent > 0 and dropped > 0  # all three orders happened
        seen_ids, after = [], None
        for _ in range(5):
            page = w.client.get("/api/desk/cases", params={"after": after} if after else {}).json()
            seen_ids += [c["id"] for c in page["cases"]]
            after = page["next"]
            if not after:
                break
        assert sorted(seen_ids) == sorted(cases)  # paging misses and repeats nothing


def test_chat_link(world):
    case = world.start()
    world.login()
    path = "/api/chat/" + world.client.get(f"/api/desk/cases/{case}").json()["chat_path"].split("/")[-1]
    world.client.cookies.clear()
    assert len(check(world.client.get(path), "/api/chat/{token}")["messages"]) == 2
    first = check(world.client.post(path, json={"text": "tomorrow evening", "client_id": "a"}), "/api/chat/{token}", "post")
    again = world.client.post(path, json={"text": "tomorrow evening", "client_id": "a"}).json()
    assert first == again and len(world.client.get(path).json()["messages"]) == 4
    changed = path[:-2] + ("11" if path.endswith("00") else "00")  # always differs from the real one
    assert world.client.get(changed).status_code == 404
    assert world.client.get("/api/chat/" + case).status_code == 404  # an id alone is not a link


def test_metrics_match_a_hand_count_of_20_cases(world):
    """6 re-attempts (one changed afterwards), 3 addresses, 2 prepaid, 2 returns, 2 STOP, 2 abusive,
    1 waiting for the desk, 1 resolved by the desk, 1 silent."""
    for n in range(6):
        case = world.start()
        world.say(case, "tomorrow evening", "yes")
    world.say(case, "tomorrow morning", "yes")  # a linked case: still one NDR, one rescue
    for _ in range(3):
        world.say(world.start("ADDRESS_ISSUE"), ADDRESS, "yes")
    for _ in range(2):
        world.say(world.start("COD_NOT_READY"), "pay online", "yes")
        world.say(world.start("CUSTOMER_REFUSED"), "send it back", "yes")
        world.say(world.start(), "STOP")
        world.say(world.start(), "useless people")
    world.say(world.start(), "I want a person")
    by_desk = world.start()
    world.say(by_desk, "I want a person")
    world.login()
    world.desk(by_desk, "takeover")
    world.desk(by_desk, "actions", {"action": "prepaid"})
    world.desk(by_desk, "close", {"note": "done"})
    world.start()  # silent
    world.client.post("/api/eval/conversations", json={"awb": world.add(), "tms_api_key": KEY})  # a 21st desk NDR
    world.rows("DELETE FROM ndrs WHERE awb=%s RETURNING 1", (f"AWB{world.numbers:03d}",))

    got = check(world.client.get("/api/desk/metrics"), "/api/desk/metrics")
    expected = {"ndrs": 20, "contacted": 20, "replied": 19, "rescues_booked": 12, "rescue_rate": None, "delivered": None,
                "returns": 2, "opted_out": 2, "desk_queue": 1, "needs_you": 1, "unknown_writes": 0}
    assert {k: got[k] for k in expected} == expected
    groups = lambda name: {g["key"]: (g["contacted"], g["rescues_booked"], g["rate"]) for g in got[name]}
    assert groups("by_reason") == {"CUSTOMER_NOT_REACHABLE": (13, 7, None), "ADDRESS_ISSUE": (3, 3, None),
                                   "COD_NOT_READY": (2, 2, None), "CUSTOMER_REFUSED": (2, 0, None)}
    assert groups("by_language") == {"en": (20, 12, None)}
    assert groups("by_resolver") == {"agent": (17, 11, None), "desk": (1, 1, None)}
    assert got["cost_per_rescue_inr"] > 0 and got["median_minutes_to_resolve"] is not None
    assert world.client.get("/api/desk/metrics", params={"brand": "Nobody"}).json()["ndrs"] == 0
    assert world.client.get("/api/desk/metrics", params={"to": "2000-01-01"}).json()["ndrs"] == 0


def test_the_webhook_is_only_a_hint(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch, HOOK_SECRET="hook-secret-value") as w:
        awb = w.add()
        assert w.client.post("/api/hooks/ndr/wrong", json={"awb": awb}).status_code == 404
        forged = {"awb": awb, "reason_code": "CUSTOMER_REFUSED", "customer": {"phone": "9999999999"}}
        for _ in range(2):  # repeated events store one row
            check(w.client.post("/api/hooks/ndr/hook-secret-value", json=forged), "/api/hooks/ndr/{secret}", "post")
        assert w.rows("SELECT awb, reason_code FROM ndrs") == [(awb, "CUSTOMER_NOT_REACHABLE")]  # from the TMS
        check(w.client.post("/api/hooks/ndr/hook-secret-value", json={"awb": "NOPE"}), "/api/hooks/ndr/{secret}", "post")
        assert w.rows("SELECT count(*) FROM cases") == [(0,)]


def test_the_webhook_is_off_without_a_secret(world):
    assert world.client.post("/api/hooks/ndr/x", json={"awb": "AWB001"}).status_code == 404
