"""The console's API (04). Access, validation and shaping only: the work is in cases/desk.py."""
import base64
import hmac
import json
import re
import time
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from app import logs, metrics
from app.api import links
from app.agent.privacy import hide_numbers
from app.api.common import Refused, is_https, limit, read_body
from app.cases import desk as desk_actions
from app.cases import store
from app.voice import calls

router = APIRouter(prefix="/api/desk")

COOKIE = "desk"
VIEWS = ("needs_you", "waiting", "rescued", "closed")
REVIEWER = "reviewer"  # its password is public: it may look, filter, take over and, on a case it holds, reply, hand back and close
REVIEWER_LIMIT = "Off for the review login: changing a booking and checking the TMS are for the desk."


class Login(BaseModel):
    operator: str = Field(min_length=1, max_length=40, pattern=r"^[^|:\x00-\x1f]+$")
    password: str = Field(min_length=1, max_length=200)


class Text(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class Note(BaseModel):
    note: str = Field(min_length=1, max_length=500)


class Reason(BaseModel):
    reason: str = Field(min_length=1, max_length=200)


class Action(BaseModel):
    action: Literal["reattempt", "address", "prepaid", "rto", "opt_out"]
    date: str | None = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    slot: Literal["morning", "afternoon", "evening"] | None = None
    line1: str | None = Field(None, max_length=200)
    landmark: str | None = Field(None, max_length=100)
    city: str | None = Field(None, max_length=60)
    pincode: str | None = Field(None, pattern=r"^[1-9][0-9]{5}$")


def _settings(request: Request):
    settings = request.app.state.settings
    if not settings.desk_enabled or request.app.state.desk is None:
        raise Refused(404, "not_found", "Not found.")
    return settings


def _fingerprint(settings) -> str:
    return links.fingerprint(settings.cookie_secret, settings.reviewer_password)


def _operator(request: Request) -> str:
    settings = _settings(request)
    token = request.cookies.get(COOKIE, "")
    if name := links.read(settings.cookie_secret, "desk", token):
        return name
    held = links.read(settings.cookie_secret, "reviewer", token)
    if held and settings.reviewer_password and hmac.compare_digest(held, _fingerprint(settings)):
        return REVIEWER
    raise Refused(401, "not_signed_in", "Sign in to use the desk.")


def _matches(given: str, password: str) -> bool:
    return bool(password) and hmac.compare_digest(given.encode(), password.encode())


@router.post("/login")
async def login(request: Request, response: Response):
    settings = _settings(request)
    await limit(request, request.app.state.logins)
    body = await read_body(request, Login)
    if not await request.app.state.failed_logins.turn():
        raise Refused(429, "rate_limited", "Too many failed sign-ins. Try again shortly.")
    if _matches(body.password, settings.desk_password):
        kind, operator = "desk", body.operator.strip()
        if operator.lower() == REVIEWER:
            raise Refused(422, "invalid_request", "That name is kept for the reviewer login.")
        value = operator
    elif _matches(body.password, settings.reviewer_password):
        kind, operator, value = "reviewer", REVIEWER, _fingerprint(settings)
    else:
        raise Refused(401, "wrong_password", "Wrong password.")
    request.app.state.failed_logins.succeeded()
    token = links.make(settings.cookie_secret, kind, value, int(time.time()) + links.DESK_HOURS * 3600)
    response.set_cookie(COOKIE, token, max_age=links.DESK_HOURS * 3600, httponly=True, samesite="strict",
                        secure=is_https(request), path="/api/desk")
    return {"operator": operator}


@router.post("/logout")
async def logout(request: Request, response: Response):
    _settings(request)  # no sign-in needed: it only removes the caller's own cookie
    response.delete_cookie(COOKIE, path="/api/desk", httponly=True, samesite="strict",
                           secure=is_https(request))
    return {"ok": True}


def _row(row: dict) -> dict:
    keys = ("awb", "brand", "reason", "language", "stage", "owner", "operator", "handoff_reason", "outcome",
            "write_status", "attempt_no", "test_data")
    return {"id": str(row["id"]), **{k: row[k] for k in keys}, "last_activity": row["last_activity"].isoformat()}


def _cursor(row: dict) -> str:
    values = [row["attempt_order"], row["created_at"].isoformat(), str(row["id"])]
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode()


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        raise Refused(422, "invalid_request", "Dates look like 2026-12-25.") from None


def _after(value: str | None) -> tuple | None:
    if not value:
        return None
    try:
        order, created, case_id = json.loads(base64.urlsafe_b64decode(value))
        return int(order), datetime.fromisoformat(created), str(case_id)
    except (ValueError, TypeError):
        raise Refused(422, "invalid_request", "Unknown page.") from None


@router.get("/cases")
async def cases(request: Request, view: str | None = None, awb: str | None = None, reason: str | None = None,
                language: str | None = None, brand: str | None = None, after: str | None = None):
    _operator(request)
    if view and view not in VIEWS:
        raise Refused(422, "invalid_request", "Unknown view.")
    state = request.app.state
    rows = await store.desk_rows(
        state.pool, state.desk.tenant, view=view, awb=awb, reason=reason, language=language, brand=brand,
        since=_day(request.query_params.get("from")), until=_day(request.query_params.get("to")), after=_after(after))
    return {"cases": [_row(r) for r in rows], "next": _cursor(rows[-1]) if len(rows) == 50 else None}


async def _find(request: Request, case_id: str) -> dict:
    row = await request.app.state.desk.row(case_id)
    if row is None:
        raise Refused(404, "case_not_found", "No such case.")
    return row


def _message(m: dict) -> dict:
    out = {"sender": m["sender"], "text": m["body"], "at": m["created_at"].isoformat()}
    if m.get("understanding"):
        out["understood"] = {k: m["understanding"].get(k) for k in ("intent", "day", "slot", "path")}
    if m.get("template") in ("unclear", "to_desk"):
        out["note"] = "Asked again" if m["template"] == "unclear" else "Sent to desk"
    return out


def _summary(write: dict) -> str:
    body, action = write["body"], write["action"]
    detail = {"reattempt": f"Re-attempt {body.get('date', '')} {body.get('slot', '')}",
              "address": f"Address change, pincode {body.get('pincode', '')}", "prepaid": "Switch to online payment",
              "rto": "Return to sender", "opt_out": "Stop messages"}[action]
    by = write["confirmed_by"]
    note = " (released)" if write["last_error"] == "RELEASED" else " (replaced)" if write["replaced_at"] else ""
    return detail + note + ("" if by == "customer" else f", by {by.split(':')[1]}")


def _write(write: dict) -> dict:
    return {"id": str(write["id"]), "action": write["action"], "status": write["status"],
            "attempts": write["attempts"], "summary": _summary(write)}


@router.get("/cases/{case_id}")
async def case(case_id: str, request: Request):
    who = _operator(request)
    state, settings = request.app.state, request.app.state.settings
    row = await _find(request, case_id)
    full = await store.newest(state.pool, row["id"])
    pii = state.service.crypto.decrypt(full["pii_enc"]) if full["pii_enc"] else {}
    writes, events = await store.history(state.pool, row["id"])
    draft = {k: v for k, v in full["draft"].items() if k in ("action", "date", "slot", "line1", "landmark", "pincode") and v}
    shipment = await state.desk.shipment(row["awb"]) | {
        "customer": pii.get("name"), "phone": pii.get("phone"), "city": full["city"], "item": full["item_name"],
        "cod_amount": None if full["cod_amount"] is None else float(full["cod_amount"])}
    detail = _row(row) | {
        "previous_case_id": row["previous_case_id"] and str(row["previous_case_id"]),
        "messages": [_message(m) for m in await store.conversation(state.pool, row["id"])],
        "writes": [_write(w) for w in writes],
        "events": [{"type": e["type"], "actor": e["actor"], "detail": e["detail"], "at": e["created_at"].isoformat()}
                   for e in events],
        "draft": draft, "shipment": shipment,
        "opted_out": await store.is_opted_out(state.pool, full),
        "chat_path": "/c/" + links.make(settings.cookie_secret, "chat", str(row["id"])),
    }
    if settings.voice_ready:
        detail["voice"] = {"why_not": await calls.refusal(state.pool, full), "ringing": await calls.ringing(state.pool, full)}
    return _for_reviewer(detail, settings, str(row["id"])) if who == REVIEWER else detail


ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")  # a booked day, which the number mask would otherwise take


def _no_numbers(value):
    if isinstance(value, str):
        return value if ISO_DATE.fullmatch(value) else hide_numbers(value)
    if isinstance(value, dict):
        return {k: _no_numbers(v) for k, v in value.items()}
    return [_no_numbers(v) for v in value] if isinstance(value, list) else value


def _for_reviewer(detail: dict, settings, case_id: str) -> dict:
    """No phone number, wherever one was typed or held. Its chat link opens a page that hides them too."""
    free_text = {"messages": [m | {"text": _no_numbers(m["text"])} for m in detail["messages"]],
                 "events": [e | {"detail": _no_numbers(e["detail"])} for e in detail["events"]],
                 "draft": _no_numbers(detail["draft"])}
    shipment = detail["shipment"]
    safe = {k: _no_numbers(shipment[k]) for k in ("customer", "city", "item", "address") if k in shipment}
    token = links.make(settings.cookie_secret, "review_chat", f"{_fingerprint(settings)}:{case_id}",
                       int(time.time()) + links.DESK_HOURS * 3600)
    return detail | free_text | {"shipment": shipment | safe | {"phone": None}, "chat_path": "/c/" + token,
                                 "limit": REVIEWER_LIMIT}


async def _change(request: Request, case_id: str, model, change, reviewer_may: bool = False):
    """Sign in, find, read the body, do it. A refusal from the desk rules is a 409."""
    operator = _operator(request)
    if operator == REVIEWER and not reviewer_may:
        raise Refused(403, "reviewer_limit", "The reviewer login cannot change a booking or check the TMS.")
    row = await _find(request, case_id)
    body = await read_body(request, model) if model else None
    try:
        return row, operator, await change(request.app.state.desk, row, operator, body)
    except desk_actions.Refused as refused:
        raise Refused(409, "not_allowed", str(refused)) from None


@router.post("/cases/{case_id}/takeover")
async def takeover(case_id: str, request: Request):
    await _change(request, case_id, None, lambda desk, row, who, _: desk.take_over(row, who), reviewer_may=True)
    return _row(await _find(request, case_id))


@router.post("/cases/{case_id}/voice")
async def voice(case_id: str, request: Request):
    """Ring the customer's open chat page. The reviewer may: it reaches no real phone, and calls are limited."""
    operator = _operator(request)
    if not request.app.state.settings.voice_ready:
        raise Refused(404, "not_found", "Not found.")
    row = await _find(request, case_id)
    full = await store.newest(request.app.state.pool, row["id"])
    if why := await calls.request(request.app.state.pool, full, operator):
        raise Refused(409, "not_allowed", why)
    return {"ok": True}


@router.post("/cases/{case_id}/messages")
async def message(case_id: str, request: Request):
    _, _, saved = await _change(request, case_id, Text, lambda desk, row, who, body: desk.reply(row, who, body.text),
                               reviewer_may=True)
    return _message(saved)


@router.post("/cases/{case_id}/writes/{write_id}/check")
async def check_write(case_id: str, write_id: str, request: Request):
    _, _, write = await _change(request, case_id, None, lambda desk, row, who, _: desk.check(row, who, write_id))
    return _write(write)


@router.post("/cases/{case_id}/writes/{write_id}/release")
async def release_write(case_id: str, write_id: str, request: Request):
    _, _, write = await _change(request, case_id, Reason,
                                lambda desk, row, who, body: desk.release(row, who, write_id, body.reason.strip()))
    return _write(write)


@router.post("/cases/{case_id}/actions")
async def action(case_id: str, request: Request):
    _, _, write = await _change(request, case_id, Action, lambda desk, row, who, body: desk.act(
        row, who, body.action, body.model_dump(exclude={"action"})))
    return _write(write)


@router.post("/cases/{case_id}/handback")
async def handback(case_id: str, request: Request):
    await _change(request, case_id, None, lambda desk, row, who, _: desk.hand_back(row, who), reviewer_may=True)
    return _row(await _find(request, case_id))


@router.post("/cases/{case_id}/close")
async def close(case_id: str, request: Request):
    await _change(request, case_id, Note, lambda desk, row, who, body: desk.close(row, who, logs.redact(body.note)),
                  reviewer_may=True)
    return _row(await _find(request, case_id))


@router.get("/brands")
async def brands(request: Request):
    _operator(request)
    state = request.app.state
    return {"brands": await store.brands(state.pool, state.desk.tenant)}


@router.get("/metrics")
async def metric_summary(request: Request, brand: str | None = None):
    _operator(request)
    state = request.app.state
    return await metrics.summary(state.pool, state.desk.tenant,
                                 _day(request.query_params.get("from")), _day(request.query_params.get("to")), brand)
