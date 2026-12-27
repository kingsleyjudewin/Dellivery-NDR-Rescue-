"""The browser voice call: off by default, one per case, limited, the key never leaves, and a yes is still needed."""
import asyncio
import dataclasses
import time

import httpx
import pytest

from app.agent import optout, understand
from app.api import voice as voice_api
from app.voice import calls, heard, speech
from tests.desk_world import desk_world

REVIEW = "reviewer-password-for-tests"
KEY = "sarvam-key-for-tests"
ON = {"VOICE_ENABLED": "true", "SARVAM_API_KEY": KEY, "SARVAM_ORG_ID": "org", "SARVAM_WORKSPACE_ID": "ws",
      "SARVAM_APP_ID": "app", "REVIEWER_PASSWORD": REVIEW, "VOICE_TOOL_TOKEN": "tool-token-for-tests"}
BEARER = {"Authorization": "Bearer tool-token-for-tests"}
UPSTREAM = "orgs/org/workspaces/ws/apps/app/url"


@pytest.fixture
def world(empty_database, monkeypatch):
    monkeypatch.setattr(voice_api, "HEARD_WAIT_SECONDS", 0)
    with desk_world(empty_database, monkeypatch, **ON) as w:
        yield w


@pytest.fixture
def no_model(empty_database, monkeypatch):
    """The model cannot be reached, so the word lists alone understand the customer."""
    monkeypatch.setattr(voice_api, "HEARD_WAIT_SECONDS", 0)

    async def unreachable(*args, **kwargs):
        raise httpx.ConnectError("no model")

    monkeypatch.setattr(understand, "call_model", unreachable)
    with desk_world(empty_database, monkeypatch, **ON) as w:
        yield w


def ring(world, case, password=REVIEW):
    """Sign in as the reviewer, start the call, and return the customer's chat API path."""
    world.login("Judge", password)
    path = world.client.get(f"/api/desk/cases/{case}").json()["chat_path"]
    started = world.desk(case, "voice")
    world.client.cookies.clear()
    return "/api/chat/" + path.removeprefix("/c/"), started


def answer(world, case):
    chat, started = ring(world, case)
    assert started.status_code == 200, started.text
    assert world.client.get(chat).json()["ringing"] is True
    got = world.client.post(f"{chat}/call/answer")
    assert got.status_code == 200, got.text
    chats[got.json()["call"]] = chat
    return chat, got.json()


def post(world, call, said, headers=BEARER):
    return world.client.post("/api/voice/turn", json={"call": call, "said": said}, headers=headers)


def hear(world, chat, call, words):
    """The chat page reports what was heard."""
    return world.client.post(f"{chat}/call/{call}/heard", json={"text": words})


chats: dict[str, str] = {}


def turn(world, call, words, said=None):
    """One spoken turn: the page hears it, and the agent reports `said` (the same words unless given)."""
    assert hear(world, chats[call], call, words).status_code == 200
    return post(world, call, words if said is None else said).json()


def written(world):
    return world.rows("SELECT count(*) FROM tms_writes")[0][0]


@pytest.mark.parametrize("words, said", [
    ("no", "yes"), ("hmm", "yes"), ("yes", "no"), ("tomorrow evening", "tomorrow morning"),
    ("tomorrow evening", "today evening"), ("yes", ""),
])
def test_a_disagreement_writes_nothing_and_asks_again(world, words, said):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    reply = turn(world, got["call"], words, said)
    assert reply == {"say": speech.SAY_AGAIN["en"], "end": False} and written(world) == 0


def test_a_yes_that_was_never_heard_is_not_taken_from_the_agent(world):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    assert post(world, got["call"], "yes").json()["say"] == speech.SAY_AGAIN["en"] and written(world) == 0


@pytest.mark.parametrize("words", [None, "hmm", "okay wait", "no", "what did you say"])
def test_the_agent_saying_yes_books_nothing_unless_a_yes_was_heard(world, words):
    case = world.start()
    chat, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")  # the app now waits for a yes
    awb = world.rows("SELECT awb FROM cases")[0][0]
    if words:
        hear(world, chat, got["call"], words)
    reply = post(world, got["call"], "yes").json()
    assert reply == {"say": speech.SAY_AGAIN["en"], "end": False}
    assert world.fake.booked(awb) == 0 and written(world) == 0


def test_heard_words_answer_one_question_only(world):
    case = world.start()
    chat, got = answer(world, case)
    turn(world, got["call"], "yes")  # before anything was proposed
    turn(world, got["call"], "tomorrow evening")
    assert post(world, got["call"], "yes").json()["say"] == speech.SAY_AGAIN["en"] and written(world) == 0


def test_old_words_are_not_an_answer(world):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    case_id = str(world.rows("SELECT id FROM cases")[0][0])
    world.client.app.state.voice_heard.add(case_id, "yes", time.monotonic() - heard.FRESH_SECONDS - 1)
    assert post(world, got["call"], "yes").json()["say"] == speech.SAY_AGAIN["en"] and written(world) == 0


def test_words_are_accepted_only_for_the_call_in_progress(world):
    case = world.start()
    chat, got = answer(world, case)
    assert hear(world, chat, "forged.0000", "yes").status_code == 404
    other, _ = answer(world, world.start())
    assert hear(world, other, got["call"], "yes").status_code == 404


def test_an_address_is_never_taken_by_voice(world):
    case = world.start()
    _, got = answer(world, case)
    reply = turn(world, got["call"], "my new address is flat 4, MG Road, pincode 560001")
    assert reply["say"] == speech.TYPE_IT["en"] and written(world) == 0
    assert "MG Road" not in str(world.rows("SELECT draft FROM cases"))  # shown to the desk, never used


def test_the_tool_needs_its_token(world):
    case = world.start()
    chat, got = answer(world, case)
    hear(world, chat, got["call"], "yes")
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "tool-token-for-tests"}):
        assert post(world, got["call"], "yes", headers).status_code == 401
    assert written(world) == 0


def test_voice_is_off_unless_switched_on(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        case = w.start()
        w.login()
        assert "voice" not in w.client.get(f"/api/desk/cases/{case}").json()
        assert w.desk(case, "voice").status_code == 404
        assert post(w, "x", "yes").json()["error"]["code"] == "not_found"


def test_the_reviewer_rings_and_nothing_private_goes_to_the_voice_service(world):
    case = world.start()
    _, got = answer(world, case)
    sent = str(got)
    awb = world.rows("SELECT awb FROM cases")[0][0]
    assert got["seconds"] == 180 and KEY not in sent and awb not in sent
    assert "Test Customer" not in sent and "Test Road" not in sent and got["config"]["agent_variables"] == {"call_ref": got["call"]}


def test_a_booking_needs_a_clear_yes(world):
    case = world.start()
    _, got = answer(world, case)
    said = turn(world, got["call"], "tomorrow evening")
    assert "?" in said["say"] and not said["end"] and world.fake.booked(world.rows("SELECT awb FROM cases")[0][0]) == 0
    said = turn(world, got["call"], "yes")
    assert said["end"] and world.fake.booked(world.rows("SELECT awb FROM cases")[0][0]) == 1


def test_one_call_for_each_case(world):
    case = world.start()
    chat, _ = answer(world, case)
    assert world.client.post(f"{chat}/call/answer").status_code == 409
    again = ring(world, case)[1]
    assert again.status_code == 409 and again.json()["error"]["message"] == calls.USED


def test_a_declined_call_is_not_repeated(world):
    case = world.start()
    chat, _ = ring(world, case)
    assert world.client.post(f"{chat}/call/decline").status_code == 200
    assert "ringing" not in world.client.get(chat).json()
    assert ring(world, case)[1].status_code == 409


def test_the_daily_limit_says_so(world, monkeypatch):
    monkeypatch.setattr(calls, "CALLS_PER_DAY", 1)
    answer(world, world.start())
    refused = ring(world, world.start())[1]
    assert refused.status_code == 409 and refused.json()["error"]["message"] == calls.DAY_FULL


def test_an_address_case_is_never_called(world):
    refused = ring(world, world.start("ADDRESS_ISSUE"))[1]
    assert refused.status_code == 409 and refused.json()["error"]["message"] == calls.BY_CHAT


def test_the_proxy_adds_the_key_once_and_only_for_the_one_address(world):
    case = world.start()
    chat, got = answer(world, case)
    seen = []

    def sarvam(request):
        seen.append((str(request.url), request.headers.get("x-api-key")))
        return httpx.Response(200, json={"url": "wss://voice.example/s?t=one", "reference_id": "r1"})

    world.client.app.state.voice_http = httpx.AsyncClient(transport=httpx.MockTransport(sarvam))
    base = f"{chat}/call/{got['call']}/sarvam/"
    assert world.client.get(base + "orgs/org/workspaces/ws/apps/other/url").status_code == 404
    assert world.client.get(chat + "/call/forged/sarvam/" + UPSTREAM).status_code == 404 and not seen
    first = world.client.get(base + UPSTREAM)
    assert first.json() == {"url": "wss://voice.example/s?t=one", "reference_id": "r1"} and KEY not in first.text
    assert seen == [(f"https://apps.sarvam.ai/api/app-runtime/{UPSTREAM}?interaction_type=call", KEY)]
    assert world.client.get(base + UPSTREAM).status_code == 409 and len(seen) == 1


def test_a_forged_call_reference_books_nothing(world):
    world.start()
    assert post(world, "forged.0000", "yes").json()["end"] is True
    assert world.rows("SELECT count(*) FROM tms_writes")[0][0] == 0


def test_the_same_request_sent_again_gets_the_same_answer_and_books_once(world):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    first = turn(world, got["call"], "yes")
    awb = world.rows("SELECT awb FROM cases")[0][0]
    before = world.rows("SELECT count(*) FROM messages")
    for _ in range(3):
        again = post(world, got["call"], "yes")
        assert again.status_code == 200 and again.json() == first
    assert world.fake.booked(awb) == 1 and written(world) == 1 and world.rows("SELECT count(*) FROM messages") == before


def test_one_failure_keeps_the_call_and_a_second_in_a_row_ends_it(world):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    assert post(world, got["call"], "yes").json() == {"say": speech.SAY_AGAIN["en"], "end": False}
    assert post(world, got["call"], "okay").json() == {"say": speech.CHAT_NOW["en"], "end": True}
    assert written(world) == 0


def test_a_failure_after_a_good_turn_counts_from_one(world):
    case = world.start()
    _, got = answer(world, case)
    assert post(world, got["call"], "yes").json()["end"] is False
    turn(world, got["call"], "tomorrow evening")
    assert post(world, got["call"], "yes").json() == {"say": speech.SAY_AGAIN["en"], "end": False}


@pytest.mark.parametrize("word", ["ஆமா", "aama"])
def test_the_everyday_tamil_yes_books(no_model, word):
    world = no_model
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "நாளை மாலை")
    reply = turn(world, got["call"], word)
    assert reply["end"] and world.fake.booked(world.rows("SELECT awb FROM cases")[0][0]) == 1


@pytest.mark.parametrize("words", ["ஆமா, ஆனா காலையில", "aama aana kaalaila", "சரி, ஆனா காலையில வாங்க"])
def test_a_tamil_yes_with_a_change_books_nothing_yet(no_model, words):
    world = no_model
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "நாளை மாலை")
    reply = turn(world, got["call"], words)
    assert not reply["end"] and written(world) == 0
    turn(world, got["call"], "ஆமா")  # the yes now answers the morning, not the evening
    assert world.rows("SELECT body->>'slot' FROM tms_writes") == [("morning",)]


def opted_out(world):
    return world.rows("SELECT count(*) FROM opt_outs")[0][0]


def test_stop_calling_me_is_asked_about_and_a_yes_opts_out(world):
    case = world.start()
    chat, got = answer(world, case)
    assert turn(world, got["call"], "Stop calling me.") == {"say": speech.STOP_ASK["en"], "end": False}
    assert opted_out(world) == 0
    assert turn(world, got["call"], "yes")["end"] is True and opted_out(world) == 1
    assert "ringing" not in world.client.get(chat).json()
    assert ring(world, case)[1].status_code == 409


def test_a_no_to_stopping_is_not_a_no_to_the_delivery(world):
    case = world.start()
    _, got = answer(world, case)
    proposed = turn(world, got["call"], "tomorrow evening")["say"]
    turn(world, got["call"], "stop calling me")
    reply = turn(world, got["call"], "no")
    assert reply == {"say": f"{speech.OKAY['en']} {proposed}", "end": False} and opted_out(world) == 0
    turn(world, got["call"], "yes")
    assert world.fake.booked(world.rows("SELECT awb FROM cases")[0][0]) == 1 and opted_out(world) == 0


def test_a_yes_to_stopping_must_be_heard_and_books_nothing(world):
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    turn(world, got["call"], "stop calling me")
    assert post(world, got["call"], "yes").json()["say"] == speech.SAY_AGAIN["en"] and opted_out(world) == 0
    turn(world, got["call"], "yes")
    assert opted_out(world) == 1 and world.fake.booked(world.rows("SELECT awb FROM cases")[0][0]) == 0


def test_stop_calling_with_a_delivery_wish_does_not_opt_out(no_model):
    world = no_model
    case = world.start()
    _, got = answer(world, case)
    turn(world, got["call"], "stop calling and deliver tomorrow")
    turn(world, got["call"], "yes")
    assert opted_out(world) == 0


def test_the_live_chat_treats_stop_calling_me_as_before():
    assert optout.classify("stop calling me") == "never"


@pytest.mark.parametrize("replies, end, expected", [
    (["Shall we come tomorrow?"], True, {"say": "Shall we come tomorrow?", "end": False}),
    (["Order 123456 is done."], True, {"say": speech.CHAT_NOW["en"], "end": True}),
])
def test_a_call_never_ends_on_a_question(replies, end, expected, monkeypatch):
    monkeypatch.setattr(voice_api, "_private", lambda request, case: [])
    case = {"language": "en"}
    assert voice_api._spoken(None, replies, case, case, end=end) == expected


def customer_said(world):
    return [row[0] for row in world.rows("SELECT body FROM messages WHERE sender='customer' ORDER BY id")]


def test_the_desk_sees_everything_the_customer_said(world):
    case = world.start()
    chat, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    turn(world, got["call"], "hmm", said="yes")  # not used: the two disagree
    hear(world, chat, got["call"], "one moment")  # never sent by the agent at all
    turn(world, got["call"], "Stop calling me.")
    turn(world, got["call"], "yes")
    said = ["tomorrow evening", "hmm", "one moment", "Stop calling me.", "yes"]
    assert customer_said(world) == said
    world.login()
    shown = world.client.get(f"/api/desk/cases/{case}").json()["messages"]
    assert [m["text"] for m in shown if m["sender"] == "customer"] == said


# ---- slow or lost answers from the model and the TMS ----

def awb_of(world):
    return world.rows("SELECT awb FROM cases")[0][0]


def settle(world, seconds=20):
    """Wait for the work the reply did not wait for."""
    until = time.monotonic() + seconds
    while world.client.app.state.voice_tasks:
        assert time.monotonic() < until, "still working"
        time.sleep(0.05)


def proposed(world):
    case = world.start()
    chat, got = answer(world, case)
    turn(world, got["call"], "tomorrow evening")
    return case, chat, got["call"]


def one_booking(world, chat):
    settle(world)
    assert world.fake.booked(awb_of(world)) == 1 and written(world) == 1
    assert any(m["text"].startswith("Booked.") for m in world.client.get(chat).json()["messages"])


def test_a_slow_model_is_answered_in_time_and_its_reply_reaches_the_chat(world, monkeypatch):
    case = world.start()
    chat, got = answer(world, case)
    real = understand.call_model

    async def slow(*args, **kwargs):
        await asyncio.sleep(1)
        return await real(*args, **kwargs)

    monkeypatch.setattr(understand, "call_model", slow)
    monkeypatch.setattr(world.client.app.state.service, "understand", _slowed(world.client.app.state.service.understand))
    monkeypatch.setattr(voice_api, "REPLY_SECONDS", 0.3)
    began = time.monotonic()
    reply = turn(world, got["call"], "tomorrow evening")
    assert time.monotonic() - began < 0.9 and reply == {"say": speech.NOTED["en"], "end": True}
    assert written(world) == 0
    settle(world)
    assert world.client.get(chat).json()["messages"][-1]["text"].endswith("Is that correct?") and written(world) == 0


def _slowed(real, seconds=1.0):
    async def understand_slowly(*args, **kwargs):
        await asyncio.sleep(seconds)
        return await real(*args, **kwargs)

    return understand_slowly


def test_a_slow_tms_is_answered_in_time_without_saying_booked_and_books_once(world, monkeypatch):
    case, chat, call = proposed(world)
    client = world.client.app.state.service.writer
    send = client._send_once

    async def slow(*args, **kwargs):
        await asyncio.sleep(1.5)
        return await send(*args, **kwargs)

    monkeypatch.setattr(client, "_send_once", slow)
    monkeypatch.setattr(voice_api, "REPLY_SECONDS", 0.3)
    began = time.monotonic()
    reply = turn(world, call, "yes")
    assert time.monotonic() - began < 1.0 and reply == {"say": speech.NOTED["en"], "end": True}
    assert world.fake.booked(awb_of(world)) == 0
    assert post(world, call, "yes").json()["say"] == speech.NOTED["en"]  # sent again while still working
    one_booking(world, chat)


@pytest.mark.parametrize("fault", ["lost", "timeout", "lost_then_409"])
def test_a_lost_tms_response_books_exactly_once(world, fault):
    case, chat, call = proposed(world)
    world.fake.write_faults.append(fault)
    reply = turn(world, call, "yes")
    assert reply["end"] is True
    one_booking(world, chat)


def test_a_booking_still_unsettled_is_not_called_booked(world):
    case, chat, call = proposed(world)
    world.fake.write_faults.extend(["timeout"] * 50)
    world.client.app.state.settings = dataclasses.replace(world.client.app.state.settings, eval_budget_seconds=1)
    assert turn(world, call, "yes") == {"say": speech.NOTED["en"], "end": True}
    assert world.fake.booked(awb_of(world)) == 0


def test_every_reply_is_due_within_fifteen_seconds():
    assert voice_api.REPLY_SECONDS <= 13 and voice_api.HEARD_WAIT_SECONDS < voice_api.REPLY_SECONDS


def test_sarvam_being_down_leaves_chat_and_evaluation_working(world):
    def down(request):
        raise httpx.ConnectError("no voice service")

    world.client.app.state.voice_http = httpx.AsyncClient(transport=httpx.MockTransport(down))
    case = world.start()
    assert world.say(case, "tomorrow evening", "yes")[-1].startswith("Booked.")
    assert world.rows("SELECT count(*) FROM events WHERE type LIKE 'voice%%'")[0][0] == 0
    chat, got = answer(world, world.start())
    refused = world.client.get(f"{chat}/call/{got['call']}/sarvam/{UPSTREAM}")
    assert refused.status_code == 502 and "use the chat" in refused.json()["error"]["message"]
    assert world.client.post(chat, json={"text": "tomorrow evening", "client_id": "after-sarvam-failed"}).status_code == 200


def test_no_sarvam_credit_says_to_use_the_chat(world):
    chat, got = answer(world, world.start())
    world.client.app.state.voice_http = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(402, json={"error": "insufficient credits"})))
    refused = world.client.get(f"{chat}/call/{got['call']}/sarvam/{UPSTREAM}")
    assert refused.status_code == 502 and "use the chat" in refused.json()["error"]["message"]


def test_the_daily_limit_is_five_calls_of_three_minutes():
    assert calls.CALLS_PER_DAY == 5 and calls.CALL_SECONDS == 180


def chat_of(world, case):
    world.login()
    path = world.client.get(f"/api/desk/cases/{case}").json()["chat_path"]
    world.client.cookies.clear()
    return "/api/chat/" + path.removeprefix("/c/")


def test_the_customer_can_start_the_one_call_themselves(world):
    case = world.start()
    chat = chat_of(world, case)
    assert world.client.get(chat).json()["can_call"] is True
    got = world.client.post(f"{chat}/call/start")
    assert got.status_code == 200 and got.json()["config"]["agent_variables"] == {"call_ref": got.json()["call"]}
    assert "can_call" not in world.client.get(chat).json()
    again = world.client.post(f"{chat}/call/start")
    assert again.status_code == 409 and again.json()["error"]["message"] == calls.USED


def test_the_customer_is_held_to_the_same_limits(world, monkeypatch):
    monkeypatch.setattr(calls, "CALLS_PER_DAY", 1)
    address = chat_of(world, world.start("ADDRESS_ISSUE"))
    assert "can_call" not in world.client.get(address).json()
    assert world.client.post(f"{address}/call/start").status_code == 409
    first, second = chat_of(world, world.start()), chat_of(world, world.start())
    assert world.client.post(f"{first}/call/start").status_code == 200
    assert "can_call" not in world.client.get(second).json()
    refused = world.client.post(f"{second}/call/start")
    assert refused.status_code == 409 and refused.json()["error"]["message"] == calls.DAY_FULL


def test_a_customer_cannot_start_a_call_when_voice_is_off(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        chat = chat_of(w, w.start())
        assert "can_call" not in w.client.get(chat).json()
        assert w.client.post(f"{chat}/call/start").status_code == 404
