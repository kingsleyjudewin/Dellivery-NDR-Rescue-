"""The customer's chat page: a signed link to one conversation, using the same handler as evaluation."""
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api import links
from app.api.common import Refused, limit, read_body
from app.cases import store
from app.cases.service import NotFound, deadline_in

router = APIRouter(prefix="/api/chat")


class Send(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_id: str = Field(min_length=1, max_length=64)


async def _case_id(request: Request, token: str) -> str:
    settings = request.app.state.settings
    await limit(request, request.app.state.chatters)
    case_id = settings.cookie_secret and links.read(settings.cookie_secret, "chat", token)
    if not case_id or await store.newest(request.app.state.pool, case_id) is None:
        raise Refused(404, "invalid_link", "This link is not valid.")
    return case_id


@router.get("/{token}")
async def read(token: str, request: Request):
    case_id = await _case_id(request, token)
    messages = await store.conversation(request.app.state.pool, case_id)
    return {"messages": [{"sender": m["sender"], "text": m["body"], "at": m["created_at"].isoformat()} for m in messages]}


@router.post("/{token}")
async def send(token: str, request: Request):
    case_id = await _case_id(request, token)
    body = await read_body(request, Send)
    if not body.text.strip():
        raise Refused(422, "invalid_request", "The message is empty.")
    state = request.app.state
    try:
        texts = await state.service.handle_message(case_id, body.text, deadline_in(state.settings.eval_budget_seconds),
                                                   body.client_id)
    except NotFound:
        raise Refused(404, "invalid_link", "This link is not valid.") from None
    return {"messages": [{"text": text} for text in texts]}
