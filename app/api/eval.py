"""The two evaluation endpoints (04). Only HTTP and validation here; the work is in cases/service.py.

The body is read by hand so that no error ever repeats what was sent, which may be a TMS key.
"""
import hashlib

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app import logs
from app.api.common import Refused, limit, read_body
from app.cases import store
from app.cases.service import NotFound, deadline_in
from app.tms.client import TmsKeyRefused, TmsUnavailable

router = APIRouter(prefix="/api/eval")


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: str = Field(pattern=r"^[\x21-\x7e]{1,256}$")  # printable ASCII: safe in a header


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


async def _read(request: Request, model: type[BaseModel]):
    if not request.app.state.settings.eval_enabled:
        raise Refused(404, "not_found", "Not found.")
    await limit(request, request.app.state.visitors)
    return await read_body(request, model)


def _replies(texts: list[str]) -> list[dict]:
    return [{"text": text} for text in texts]


@router.post("/conversations")
async def start(request: Request):
    body = await _read(request, Start)
    state = request.app.state
    logs.hide(body.tms_api_key)
    tenant = hashlib.sha256(body.tms_api_key.encode()).hexdigest()  # as in main.key_hash
    await store.save_tenant_key(state.pool, tenant, state.service.crypto.encrypt(body.tms_api_key))
    try:
        case_id, texts = await state.service.start_case(tenant, body.awb, deadline_in(state.settings.eval_budget_seconds))
    except TmsKeyRefused:
        await store.drop_unused_tenant(state.pool, tenant)
        raise Refused(401, "key_refused", "The TMS refused this key.") from None
    except NotFound:
        raise Refused(404, "awb_not_found", "No delivery failure was found for this AWB.") from None
    except TmsUnavailable:
        raise Refused(503, "tms_unavailable", "The TMS is not answering. Try again shortly.") from None
    return {"conversation_id": case_id, "messages": _replies(texts)}


@router.post("/conversations/{conversation_id}/messages")
async def message(conversation_id: str, request: Request):
    body = await _read(request, Message)
    if not body.text.strip():
        raise Refused(422, "invalid_request", "The message is empty.")
    state = request.app.state
    try:
        texts = await state.service.handle_message(conversation_id, body.text,
                                                   deadline_in(state.settings.eval_budget_seconds))
    except NotFound:
        raise Refused(404, "conversation_not_found", "No such conversation.") from None
    return {"messages": _replies(texts)}
