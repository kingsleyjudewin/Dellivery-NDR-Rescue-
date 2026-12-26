"""Asking us to stop, in all four languages, with and without the model (audit H-5)."""
import pytest

from app.agent import privacy
from app.agent.replies import TEMPLATES
from tests.service_world import label
from tests.test_service import run

STOPS = [
    # the audit's misses
    "stop it", "please stop", "dont text me again", "do not contact me", "don't send me any more messages",
    "no more messages", "remove my number", "band karo", "msg band karo", "मुझे मैसेज मत भेजिए", "मैसेज बंद करो",
    "மெசேஜ் அனுப்பாதீங்க", "இனிமே எனக்கு மெசேஜ் அனுப்பாதீங்க", "inimel message anupadhinga",
    # the same patterns, said other ways
    "STOP", "stop!!", "Stop messaging me please", "never message me again", "please do not text me", "stop texting me",
    "delete my number", "unsubscribe", "mujhe message mat bhejo", "messages mat bhejna", "बंद करो", "संदेश मत भेजें",
    "செய்தி அனுப்ப வேண்டாம்", "msg anuppatheenga", "message anuppa vendam", "நிறுத்துங்க",
]
NOT_STOPS = [
    "stop wasting my time", "bus stop pe hoon", "stop calling and deliver tomorrow",
    "Why did you stop messaging me? deliver tomorrow", "tomorrow evening", "I did not get your message",
    "message nahi aaya", "dont deliver today, I will message you", "please call me, dont come in the morning",
    "मैसेज नहीं आया", "parcel mat bhejo, main bahar hoon", "I am near the bus stop", "band hai dukaan, kal aana",
    "அந்த message வந்தது", "तुम लोग बेकार हो, परेशान मत करो।", "don't worry, send it tomorrow",
]
UNSURE = ["leave me alone", "do not disturb", "pareshan mat karo", "stop messaging me and deliver tomorrow"]
ASK = TEMPLATES["ask_stop"]["en"]


def read(text):
    return privacy.prepare(text, privacy.Case("CUSTOMER_NOT_REACHABLE"))


@pytest.mark.parametrize("text", STOPS)
def test_a_request_to_stop_is_recognised_without_the_model(text):
    assert read(text).understanding.intent == "opt_out"


@pytest.mark.parametrize("text", NOT_STOPS)
def test_a_normal_message_opts_nobody_out(text):
    got = read(text)
    assert not got.ask_stop and (got.understanding is None or got.understanding.intent != "opt_out")


@pytest.mark.parametrize("text", ["stop wasting my time", "bus stop pe hoon", "stop calling and deliver tomorrow"])
def test_the_model_cannot_opt_out_on_these(empty_database, text):
    async def scenario(w):
        w.script.answers[text] = label("opt_out")
        case, _ = await w.start()
        await w.say(case, text)
        assert await w.rows("SELECT count(*) FROM opt_outs") == [(0,)]

    run(empty_database, scenario)


@pytest.mark.parametrize("text", UNSURE)
def test_when_unsure_it_asks_and_yes_opts_out(empty_database, text):
    async def scenario(w):
        case, _ = await w.start()
        assert await w.say(case, text) == [ASK]
        assert await w.say(case, "yes") == [TEMPLATES["done_opt_out"]["en"]]
        assert await w.say(case, "tomorrow evening") == [] and w.fake.booked() == 0

    run(empty_database, scenario)


def test_the_question_is_asked_once_and_no_keeps_the_conversation(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        assert await w.say(case, "leave me alone") == [ASK]
        assert await w.say(case, "no") == [TEMPLATES["ask_day_slot"]["en"]]
        assert ASK not in await w.say(case, "leave me alone")
        assert await w.rows("SELECT count(*) FROM opt_outs") == [(0,)]

    run(empty_database, scenario)


def test_a_yes_to_the_stop_question_never_books(empty_database):
    async def scenario(w):
        case, _ = await w.start()
        await w.say(case, "tomorrow evening")
        assert await w.say(case, "leave me alone") == [ASK]
        await w.say(case, "yes")
        assert w.fake.booked() == 0 and await w.rows("SELECT count(*) FROM opt_outs") == [(1,)]

    run(empty_database, scenario)
