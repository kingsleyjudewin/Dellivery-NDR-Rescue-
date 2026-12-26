"""The reviewer login: a public password that can view, filter and take over, and never sees a phone number."""
import re

import pytest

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


def test_the_reviewer_sees_no_phone_number_and_no_chat_link(world):
    case = world.start()
    world.say(case, "my number is 98765 43210, come tomorrow")
    world.login()
    full = world.client.get(f"/api/desk/cases/{case}").json()
    assert full["shipment"]["phone"] and full["chat_path"].startswith("/c/")
    review(world)
    response = world.client.get(f"/api/desk/cases/{case}")
    seen = response.json()
    assert seen["shipment"]["phone"] is None and seen["chat_path"] == ""
    assert "98765" not in response.text and full["shipment"]["phone"] not in response.text
    assert not any(PHONE.search(m["text"]) for m in seen["messages"])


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


@pytest.mark.parametrize("verb, body", [("messages", {"text": "hi"}), ("close", {"note": "x"}),
                                        ("actions", {"action": "rto"}),
                                        ("writes/00000000-0000-0000-0000-000000000000/check", None),
                                        ("writes/00000000-0000-0000-0000-000000000000/release", {"reason": "x"})])
def test_the_reviewer_cannot_send_write_close_or_release(world, verb, body):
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
