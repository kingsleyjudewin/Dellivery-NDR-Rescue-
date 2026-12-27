"""The customer's chat page: a signed link to one conversation, using the same handler as evaluation."""
import hmac
import time
from collections.abc import Callable

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.agent import privacy
from app.agent.privacy import hide_numbers
from app.api import links
from app.api.common import Refused, limit, read_body
from app.cases import store
from app.cases.service import NotFound, deadline_in
from app.tms.limiter import Limiter
from app.voice import calls

router = APIRouter(prefix="/api/chat")

# The reviewer password is public and opens these pages, and each message may cost a model call.
MESSAGES, WINDOW_SECONDS = 20, 600
TOO_MANY = "Too many messages. Please wait a few minutes, then send again. STOP still works."


def message_limiter() -> Limiter:
    """Customer messages per order, from the chat page only. In memory, so one process is assumed (ARCHITECTURE.md)."""
    return Limiter(limit=MESSAGES, window=WINDOW_SECONDS)


async def _count(request: Request, case_id: str, text: str) -> None:
    """Refuses the message once the order has had its share. STOP is never counted or refused."""
    case = await store.newest(request.app.state.pool, case_id)
    stop = privacy.prepare(text, privacy.Case(case["reason_code"])).understanding
    if stop and stop.intent == "opt_out":
        return
    order = f"{case['tenant_id']}:{case['ndr_id']}"  # every link to this order shares one count
    if not await request.app.state.chat_messages.acquire(order, time.monotonic()):
        raise Refused(429, "too_many_messages", TOO_MANY)


class Send(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_id: str = Field(min_length=1, max_length=64)


def _reviewers(settings, token: str) -> str | None:
    """The case of a reviewer's link, while the reviewer password is still the one it was made with."""
    held = links.read(settings.cookie_secret, "review_chat", token)
    if not held or not settings.reviewer_password:
        return None
    fingerprint, _, case_id = held.partition(":")
    current = links.fingerprint(settings.cookie_secret, settings.reviewer_password)
    return case_id if hmac.compare_digest(fingerprint, current) else None


async def _open(request: Request, token: str) -> tuple[str, Callable[[str], str]]:
    """The case, and how its text is shown: a reviewer's link hides phone numbers."""
    settings = request.app.state.settings
    await limit(request, request.app.state.chatters)
    case_id, shown = None, str
    if settings.cookie_secret:
        case_id = links.read(settings.cookie_secret, "chat", token)
        if not case_id:
            case_id, shown = _reviewers(settings, token), hide_numbers
    if not case_id or await store.newest(request.app.state.pool, case_id) is None:
        raise Refused(404, "invalid_link", "This link is not valid.")
    return case_id, shown


@router.get("/{token}")
async def read(token: str, request: Request):
    case_id, shown = await _open(request, token)
    messages = await store.conversation(request.app.state.pool, case_id)
    found = {"messages": [{"sender": m["sender"], "text": shown(m["body"]), "at": m["created_at"].isoformat()} for m in messages]}
    pool = request.app.state.pool
    if request.app.state.settings.voice_ready:
        case = await store.newest(pool, case_id)
        if await calls.ringing(pool, case):
            found["ringing"] = True
        elif await calls.refusal(pool, case) is None:
            found["can_call"] = True
    return found


@router.post("/{token}")
async def send(token: str, request: Request):
    case_id, shown = await _open(request, token)
    body = await read_body(request, Send)
    if not body.text.strip():
        raise Refused(422, "invalid_request", "The message is empty.")
    await _count(request, case_id, body.text)
    state = request.app.state
    try:
        texts = await state.service.handle_message(case_id, body.text, deadline_in(state.settings.eval_budget_seconds),
                                                   body.client_id)
    except NotFound:
        raise Refused(404, "invalid_link", "This link is not valid.") from None
    return {"messages": [{"text": shown(text)} for text in texts]}
