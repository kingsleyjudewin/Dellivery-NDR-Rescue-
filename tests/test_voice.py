"""The browser voice call: off by default, one per case, limited, the key never leaves, and a yes is still needed."""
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
    assert "MG Road" not in str(world.rows("SELECT body FROM messages"))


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
