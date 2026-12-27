"""The browser voice call: ringing on the chat page, the key-holding proxy, and each spoken turn."""
import asyncio
import logging
import secrets
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.agent import replies as templates
from app.agent.address import is_phrase, made_of, phrases
from app.api import links
from app.api.chat import _open
from app.api.common import Refused, limit, read_body
from app.cases import store
from app.cases.service import deadline_in
from app.voice import calls, heard, speech

router = APIRouter(prefix="/api")
log = logging.getLogger("app.voice")

SARVAM = "https://apps.sarvam.ai/api/app-runtime/"
REPLY_SECONDS = 12.0  # every turn answers by then: the agent's tool gives up at 20, and the network takes some
GRACE_SECONDS = 30
HEARD_WAIT_SECONDS = 3.0  # the page's words may arrive just after the agent's tool call


class Turn(BaseModel):
    call: str = Field(min_length=1, max_length=600)
    said: str = Field(default="", max_length=2000)  # the agent's account: compared, never used


class Words(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _settings(request: Request):
    settings = request.app.state.settings
    if not settings.voice_ready:
        raise Refused(404, "not_found", "Not found.")
    return settings


def _case_of(settings, call: str) -> str | None:
    return links.read(settings.cookie_secret, "voice", call)


def _private(request: Request, case) -> list[str]:
    pii = request.app.state.service.crypto.decrypt(case["pii_enc"]) if case["pii_enc"] else {}
    return speech.private_values(case, pii)


@router.post("/chat/{token}/call/answer")
async def answer(token: str, request: Request):
    settings = _settings(request)
    case_id, _ = await _open(request, token)
    pool = request.app.state.pool
    case = await store.newest(pool, case_id)
    if why := await calls.answer(pool, case):
        raise Refused(409, "call_refused", why)
    call = links.make(settings.cookie_secret, "voice", str(case["id"]), int(time.time()) + calls.CALL_SECONDS + GRACE_SECONDS)
    # The greeting is what the chat last asked, made safe to say.
    asked = await _last_asked(pool, case)
    return {"call": call, "seconds": calls.CALL_SECONDS, "config": {
        "org_id": settings.sarvam_org_id, "workspace_id": settings.sarvam_workspace_id, "app_id": settings.sarvam_app_id,
        "user_identifier_type": "custom", "user_identifier": secrets.token_hex(8),
        "agent_variables": {"call_ref": call},
        "initial_language_name": speech.LANGUAGE_NAMES.get(case["language"], "English"),
        "initial_bot_message": speech.safe(asked, _private(request, case), case["language"]) if asked else None}}


@router.post("/chat/{token}/call/start")
async def start(token: str, request: Request):
    """The customer asks to talk: the same call, with the same limits, without waiting for the desk to ring."""
    _settings(request)
    case_id, _ = await _open(request, token)
    case = await store.newest(request.app.state.pool, case_id)
    if why := await calls.request(request.app.state.pool, case, "customer"):
        raise Refused(409, "call_refused", why)
    return await answer(token, request)


@router.post("/chat/{token}/call/decline")
async def decline(token: str, request: Request):
    _settings(request)
    case_id, _ = await _open(request, token)
    case = await store.newest(request.app.state.pool, case_id)
    if why := await calls.decline(request.app.state.pool, case):
        raise Refused(409, "call_refused", why)
    return {"ok": True}


@router.get("/chat/{token}/call/{call}/sarvam/{path:path}")
async def signed_url(token: str, call: str, path: str, request: Request):
    """The one request the browser SDK makes with a key. The key is added here and never sent back."""
    settings = _settings(request)
    case_id, _ = await _open(request, token)
    case = await store.newest(request.app.state.pool, case_id)
    wanted = (f"orgs/{settings.sarvam_org_id}/workspaces/{settings.sarvam_workspace_id}"
              f"/apps/{settings.sarvam_app_id}/url")
    if _case_of(settings, call) != str(case["id"]) or path != wanted:
        raise Refused(404, "not_found", "Not found.")
    if why := await calls.connect(request.app.state.pool, case):
        raise Refused(409, "call_refused", why)
    params = {"interaction_type": "call"}
    if settings.sarvam_app_version:
        params["version"] = settings.sarvam_app_version
    try:
        answer_ = await request.app.state.voice_http.get(SARVAM + wanted, params=params,
                                                         headers={"X-API-Key": settings.sarvam_api_key})
        data = answer_.json() if answer_.status_code == 200 else {}
        url, reference = data.get("url"), data.get("reference_id")
    except Exception:
        url = reference = None
    if not url or not reference or settings.sarvam_api_key in url:
        raise Refused(502, "voice_unavailable", "The voice service could not start. Please use the chat.")
    return {"url": url, "reference_id": reference}


@router.post("/chat/{token}/call/{call}/heard")
async def heard_words(token: str, call: str, request: Request):
    """The chat page reports what the voice service's speech-to-text heard the customer say."""
    settings = _settings(request)
    case_id, _ = await _open(request, token)
    case = await store.newest(request.app.state.pool, case_id)
    if _case_of(settings, call) != str(case["id"]):
        raise Refused(404, "not_found", "Not found.")
    await limit(request, request.app.state.chatters)
    body = await read_body(request, Words)
    text = body.text.strip()
    if text:  # saved as heard, so the desk sees everything the customer said, used or not
        saved = await store.save_customer_message(request.app.state.pool, case, text, None)
        request.app.state.voice_heard.add(str(case["id"]), text, time.monotonic(), saved)
    return {"ok": True}


async def _words(request: Request, case_id: str) -> tuple[str, int | None]:
    until = time.monotonic() + HEARD_WAIT_SECONDS
    while True:
        words, saved = request.app.state.voice_heard.take(case_id, time.monotonic())
        if words or time.monotonic() >= until:
            return words, saved
        await asyncio.sleep(0.1)


@router.post("/voice/turn")
async def turn(request: Request):
    """Called by the voice agent's tool for each thing the customer says. Our rules answer, as in the chat."""
    settings = _settings(request)
    await limit(request, request.app.state.voice_turns)
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.encode(), settings.voice_tool_token.encode()):
        raise Refused(401, "unauthorized", "Not allowed.")
    body = await read_body(request, Turn)
    case_id = _case_of(settings, body.call)
    pool = request.app.state.pool
    case = case_id and await store.newest(pool, case_id)
    if not case:  # changed, or past the call's time
        return {"say": speech.in_language(speech.TIME_UP, "en"), "end": True}
    # The work is never cut short: if it is slow the agent is told so, and the result appears in the chat.
    tasks = request.app.state.voice_tasks
    task = asyncio.create_task(_turn(request, case, body))
    tasks.add(task)
    task.add_done_callback(lambda done: _finished(tasks, done))
    done, _ = await asyncio.wait({task}, timeout=REPLY_SECONDS)
    return task.result() if done else _say(speech.NOTED, case["language"], end=True)


def _finished(tasks: set, task: asyncio.Task) -> None:
    tasks.discard(task)
    if not task.cancelled() and task.exception():
        log.warning("voice turn failed: %s", type(task.exception()).__name__)


async def _turn(request: Request, case, body: Turn) -> dict:
    pool, heard_ = request.app.state.pool, request.app.state.voice_heard
    async with heard_.turns[str(case["id"])]:
        case = await store.newest(pool, case["id"])  # it may have changed while we waited
        words, saved = await _words(request, str(case["id"]))
        if not words and (first := heard_.repeated(body.call, body.said, time.monotonic())):
            return first  # the same request again: the same answer, and nothing is done twice
        answer_ = await _answer(request, case, body, words, saved)
        heard_.remember(body.call, body.said, answer_, time.monotonic())
        return answer_


def _say(lines: dict[str, str], language: str, end: bool = False) -> dict:
    return {"say": speech.in_language(lines, language), "end": end}


async def _last_asked(pool, case) -> list[str]:
    """What the chat last said to the customer, past anything they have said since."""
    asked = []
    for message in reversed(await store.conversation(pool, case["id"])):
        if message["sender"] != "customer":
            asked.insert(0, message["body"])
        elif asked:
            break
    return asked


async def _stop_asked(pool, case) -> bool:
    """Is our "Should we stop contacting you?" still waiting for its answer?"""
    async with pool.connection() as conn:
        row = await (await conn.execute(
            "SELECT type FROM events WHERE case_id=%s AND type IN ('voice_stop_asked','voice_stop_answered')"
            " ORDER BY id DESC LIMIT 1", (case["id"],))).fetchone()
    return bool(row) and row[0] == "voice_stop_asked"


async def _record(pool, case, event: str) -> None:
    async with pool.connection() as conn, conn.transaction():
        await store.record(conn, case["id"], event, actor="customer")


async def _answer(request: Request, case, body: Turn, words: str, saved: int | None) -> dict:
    """One thing the customer said, turned into one thing to say."""
    pool, service = request.app.state.pool, request.app.state.service
    heard_ = request.app.state.voice_heard
    language = case["language"]
    if not words or not heard.agrees(words, body.said):  # nothing is written; twice in a row ends the call
        if heard_.failed(body.call) > 1:
            return _say(speech.CHAT_NOW, language, end=True)
        return _say(speech.SAY_AGAIN, language)
    heard_.understood(body.call)
    if heard.is_address(words):
        return _say(speech.TYPE_IT, language)
    stopping = is_phrase(words, speech.STOP_CALLING)
    if await _stop_asked(pool, case):
        await _record(pool, case, "voice_stop_answered")
        if made_of(words, phrases("yes")):
            replies = await service.opt_out(case, saved, deadline_in(request.app.state.settings.eval_budget_seconds))
            return _spoken(request, replies, case, case, end=True)
        if made_of(words, phrases("no")):  # a "no" to stopping, not to the delivery we proposed
            asked = await _last_asked(pool, case)
            again = speech.safe(asked, _private(request, case), language)
            return {"say": f"{speech.in_language(speech.OKAY, language)} {again}", "end": False}
        if stopping:  # asked once already: not asked again, and repeating it is not a yes
            return _say(speech.CHAT_NOW, language, end=True)
    elif stopping and case["stage"] != "closed":
        await _record(pool, case, "voice_stop_asked")
        return _say(speech.STOP_ASK, language)
    budget = request.app.state.settings.eval_budget_seconds  # as long as the chat would take
    replies = await service.handle_message(str(case["id"]), words[:2000], deadline_in(budget), message_id=saved)
    now = await store.newest(pool, case["id"])
    if not replies:
        return _say(speech.BY_TEAM, now["language"], end=True)
    return _spoken(request, replies, case, now, end=now["stage"] == "closed" or now["owner"] != "agent")


def _spoken(request: Request, replies: list[str], case, now, *, end: bool) -> dict:
    unsettled = {templates.render("write_unknown", language) for language in (case["language"], now["language"])}
    if unsettled & set(replies):  # the booking is still being checked: never "booked", and no more questions
        return _say(speech.NOTED, now["language"], end=True)
    said = speech.safe(replies, _private(request, case) + _private(request, now), now["language"])
    if "?" in said:  # never hang up on our own question
        end = False
    elif end and said == speech.in_language(speech.ON_SCREEN, now["language"]):  # nor after asking for a yes or no
        said = speech.in_language(speech.CHAT_NOW, now["language"])
    return {"say": said, "end": end}
