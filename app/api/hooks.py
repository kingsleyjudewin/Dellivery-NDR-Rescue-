"""The TMS webhook. It has no signature, so it is only a hint (ARCHITECTURE.md): take the AWB, ask the TMS."""
import hmac
import time

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api.common import Refused, limit, read_body
from app.cases import store
from app.tms.client import TmsError

router = APIRouter(prefix="/api/hooks")


class Hint(BaseModel):
    awb: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9-]+$")


@router.post("/ndr/{secret}")
async def ndr_hint(secret: str, request: Request):
    state = request.app.state
    expected = state.settings.hook_secret
    if not expected or state.desk is None or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise Refused(404, "not_found", "Not found.")
    await limit(request, state.hinters)
    hint = await read_body(request, Hint)
    try:
        tms = await state.service.background(state.desk.tenant)
        ndr = await tms.get_ndr(hint.awb, time.monotonic() + 10)
    except TmsError:
        return {"ok": True}  # the sweep will find it
    if ndr and ndr.get("status") == "open":
        customer = ndr.get("customer") or {}
        pii = {"name": customer.get("name"), "phone": customer.get("phone"),
               "line1": (ndr.get("address") or {}).get("line1")}
        async with state.pool.connection() as conn, conn.transaction():
            await store.save_ndr(conn, state.desk.tenant, ndr, state.service.crypto.phone_hash(customer.get("phone") or ""),
                                 state.service.crypto.encrypt(pii))
    return {"ok": True}
