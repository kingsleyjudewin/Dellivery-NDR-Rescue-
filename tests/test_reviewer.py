"""The reviewer login: a public password that can view, take over and answer, and never sees a phone number."""
import re
from pathlib import Path

import pytest

from app.api import links
from tests.desk_world import PASSWORD, desk_world

REVIEW = "reviewer-password-for-tests"
PHONE = re.compile(r"\d(?:[\s\-.()]*\d){9}")


@pytest.fixture
def world(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch, REVIEWER_PASSWORD=REVIEW) as w:
        yield w


def review(world):
    return world.login("Judge Judy", REVIEW)


def test_the_reviewer_signs_in_as_reviewer_whatever_name_is_typed(world):
    response = review(world)
    assert response.status_code == 200 and response.json() == {"operator": "reviewer"}
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=43200" in cookie
    for path in ("/api/desk/cases", "/api/desk/metrics", "/api/desk/brands"):
        assert world.client.get(path).status_code == 200


def test_the_reviewer_login_is_off_without_a_password(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        assert w.login("Judge", REVIEW).status_code == 401
        assert w.login("Judge", "").status_code == 422


def test_the_reviewer_sees_no_phone_number(world):
    case = world.start()
    world.say(case, "my number is 98765 43210, come tomorrow")
    world.login()
    full = world.client.get(f"/api/desk/cases/{case}").json()
    assert full["shipment"]["phone"] and full["chat_path"].startswith("/c/")
    review(world)
    response = world.client.get(f"/api/desk/cases/{case}")
    seen = response.json()
    assert seen["shipment"]["phone"] is None and seen["limit"] and "limit" not in full
    assert "98765" not in response.text and full["shipment"]["phone"] not in response.text
    assert not any(PHONE.search(m["text"]) for m in seen["messages"])


def test_the_reviewer_still_sees_the_date_the_customer_asked_for(world):
    case = world.start()
    world.say(case, "tomorrow evening")
    review(world)
    draft = world.client.get(f"/api/desk/cases/{case}").json()["draft"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", draft["date"]), draft


def chat_link(world, case) -> str:
    review(world)
    path = world.client.get(f"/api/desk/cases/{case}").json()["chat_path"]
    world.client.cookies.clear()  # the chat page needs the link only
    return "/api/chat/" + path.removeprefix("/c/")


def test_the_reviewers_chat_link_opens_and_hides_phone_numbers(world):
    case = world.start()
    world.say(case, "my number is 98765 43210, come tomorrow")
    url = chat_link(world, case)
    opened = world.client.get(url)
    assert opened.status_code == 200 and "[number]" in opened.text and not PHONE.search(
        " ".join(m["text"] for m in opened.json()["messages"]))
    sent = world.client.post(url, json={"text": "call 9876543210, tomorrow evening", "client_id": "one"})
    assert sent.status_code == 200 and sent.json()["messages"], sent.text
    assert "9876543210" not in sent.text and "9876543210" not in world.client.get(url).text


def test_the_operators_chat_link_shows_what_was_typed(world):
    case = world.start()
    world.say(case, "my number is 98765 43210")
    world.login()
    path = world.client.get(f"/api/desk/cases/{case}").json()["chat_path"]
    assert "98765 43210" in world.client.get("/api/chat/" + path.removeprefix("/c/")).text


@pytest.mark.parametrize("new", ["another-password", ""])
def test_changing_or_removing_the_password_ends_reviewer_chat_links(world, new):
    url = chat_link(world, world.start())
    settings = world.client.app.state.settings
    world.client.app.state.settings = type(settings)(**{**settings.__dict__, "reviewer_password": new})
    assert world.client.get(url).status_code == 404


def test_a_reviewers_chat_link_expires_and_cannot_be_made_into_a_full_one(world):
    case = world.start()
    url = chat_link(world, case)
    secret = world.client.app.state.settings.cookie_secret
    token = url.removeprefix("/api/chat/")
    assert links.read(secret, "chat", token) is None
    held = links.read(secret, "review_chat", token)
    old = links.make(secret, "review_chat", held, 1)
    assert world.client.get(f"/api/chat/{old}").status_code == 404


def test_the_reviewer_still_sees_cost_per_rescue(world):
    review(world)
    assert "cost_per_rescue_inr" in world.client.get("/api/desk/metrics").json()
    page = (Path(__file__).parents[1] / "web" / "src" / "Results.tsx").read_text()
    assert "Cost per rescue" in page


def test_the_console_turns_off_each_control_the_server_refuses():
    page = (Path(__file__).parents[1] / "web" / "src" / "Case.tsx").read_text()
    for control in ('(c.limit\n            ? <Card title="Act for the customer">',       # actions
                    '(c.limit\n              ? <span className="label">Check TMS again'):  # check and release
        assert control in page, control
    assert page.count("c.limit") == 4, "no other control is turned off for the reviewer"


def events(world, case) -> list[tuple[str, str]]:
    return [(e["type"], e["actor"]) for e in world.client.get(f"/api/desk/cases/{case}").json()["events"]]


def test_the_reviewer_replies_on_a_case_it_holds_and_the_customer_sees_it(world):
    case = world.start()
    url = chat_link(world, case)
    review(world)
    world.desk(case, "takeover")
    sent = world.desk(case, "messages", {"text": "We are looking at your order."})
    assert sent.status_code == 200 and sent.json()["sender"] == "operator", sent.text
    assert ("operator_replied", "operator:reviewer") in events(world, case)
    last = world.client.get(url).json()["messages"][-1]
    assert (last["sender"], last["text"]) == ("operator", "We are looking at your order.")


def test_the_reviewer_closes_a_case_it_holds(world):
    case = world.start()
    review(world)
    world.desk(case, "takeover")
    closed = world.desk(case, "close", {"note": "spoke to the customer"})
    assert closed.status_code == 200 and closed.json()["stage"] == "closed", closed.text
    assert ("closed", "operator:reviewer") in events(world, case)


@pytest.mark.parametrize("verb, body", [("messages", {"text": "hi"}), ("close", {"note": "x"})])
@pytest.mark.parametrize("holder", [None, "Asha"])
def test_the_reviewer_cannot_send_or_close_on_a_case_it_does_not_hold(world, verb, body, holder):
    case = world.start()
    if holder:
        world.login(holder)
        world.desk(case, "takeover")
    review(world)
    before = world.client.get(f"/api/desk/cases/{case}").json()
    refused = world.desk(case, verb, body)
    assert refused.status_code == 409, refused.text
    after = world.client.get(f"/api/desk/cases/{case}").json()
    assert (after["stage"], after["messages"]) == (before["stage"], before["messages"])


def test_the_reviewer_cannot_send_after_an_opt_out(world):
    case = world.start()
    review(world)
    world.desk(case, "takeover")
    world.say(case, "STOP")
    refused = world.desk(case, "messages", {"text": "one more thing"})
    assert refused.status_code == 409, refused.text
    assert "one more thing" not in world.client.get(f"/api/desk/cases/{case}").text


def test_the_reviewer_takes_over_and_the_timeline_says_reviewer(world):
    case = world.start()
    review(world)
    taken = world.desk(case, "takeover")
    assert taken.status_code == 200 and taken.json()["operator"] == "reviewer"
    assert world.say(case, "come tomorrow evening") == []
    events = world.client.get(f"/api/desk/cases/{case}").json()["events"]
    assert ("taken_over", "operator:reviewer") in [(e["type"], e["actor"]) for e in events]
    handed = world.desk(case, "handback")
    assert handed.status_code == 200 and handed.json()["owner"] == "agent"


@pytest.mark.parametrize("verb, body", [("actions", {"action": "rto"}),
                                        ("writes/00000000-0000-0000-0000-000000000000/check", None),
                                        ("writes/00000000-0000-0000-0000-000000000000/release", {"reason": "x"})])
def test_the_reviewer_cannot_change_a_booking_check_or_release(world, verb, body):
    case = world.start()
    review(world)
    world.desk(case, "takeover")
    response = world.desk(case, verb, body)
    assert response.status_code == 403, response.text
    assert response.json()["error"]["code"] == "reviewer_limit"


def test_the_reviewer_cannot_take_or_hand_back_an_operators_case(world):
    case = world.start()
    world.login()
    world.desk(case, "takeover")
    review(world)
    assert world.desk(case, "takeover").status_code == 409
    assert world.desk(case, "handback").status_code == 409


def test_nobody_else_can_be_called_reviewer(world):
    assert world.login("Reviewer", PASSWORD).status_code == 422


@pytest.mark.parametrize("new", ["another-password", ""])
def test_changing_or_removing_the_password_ends_reviewer_sessions_only(world, new):
    world.login()
    desk_cookie = world.client.cookies["desk"]
    world.client.cookies.clear()
    review(world)
    reviewer_cookie = world.client.cookies["desk"]
    world.client.cookies.clear()
    settings = world.client.app.state.settings
    world.client.app.state.settings = type(settings)(**{**settings.__dict__, "reviewer_password": new})
    assert world.client.get("/api/desk/cases", headers={"cookie": f"desk={reviewer_cookie}"}).status_code == 401
    assert world.client.get("/api/desk/cases", headers={"cookie": f"desk={desk_cookie}"}).status_code == 200
