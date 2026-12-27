"""Reading a request and answering with an error, for every API."""
import asyncio
import os
import time
from collections import deque
from uuid import uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

MAX_BODY_BYTES = 16 * 1024


class Refused(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "request_id": uuid4().hex}}
    return JSONResponse(body, status_code=status)


def behind_render() -> bool:
    return os.environ.get("RENDER") == "true"  # Render sets this in every service it runs


def client_address(request: Request) -> str:
    """Never from a header the caller can choose.

    On Render every public request comes through Cloudflare, which states the caller's address in
    CF-Connecting-IP and refuses a request that arrives with its own. Elsewhere the header means nothing.
    """
    if behind_render() and (stated := request.headers.get("cf-connecting-ip")):
        return stated
    return request.client.host if request.client else "unknown"


def is_https(request: Request) -> bool:
    return behind_render() or request.url.scheme == "https"


class FailedLogins:
    """After many failed logins, from anywhere, attempts are taken one at a time.

    It reads nothing the caller sends. Nobody stays locked out: a turn comes within seconds, and
    the slowness ends when the failures grow old. In memory, so one process is assumed (ARCHITECTURE.md).
    """
    free, window, spacing, longest_wait = 20, 600.0, 3.0, 15.0

    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.failures: deque[float] = deque()  # an attempt counts as failed until it succeeds
        self.next_turn = 0.0

    async def turn(self) -> bool:
        """False if the queue is too long to wait in."""
        now = self.clock()
        while self.failures and now - self.failures[0] >= self.window:
            self.failures.popleft()
        if len(self.failures) < self.free:
            self.failures.append(now)
            return True
        at = max(now, self.next_turn)
        if at - now > self.longest_wait:
            return False
        self.next_turn = at + self.spacing
        self.failures.append(now)
        if at > now:
            await self.sleep(at - now)
        return True

    def succeeded(self) -> None:
        if self.failures:
            self.failures.pop()


async def limit(request: Request, limiter) -> None:
    if not await limiter.acquire(client_address(request), time.monotonic()):
        raise Refused(429, "rate_limited", "Too many requests. Try again shortly.")


async def read_body(request: Request, model: type[BaseModel]):
    """Read by hand so that no error ever repeats what was sent, which may be a key or password."""
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise Refused(422, "too_large", "The request body is too large.")
    try:
        return model.model_validate_json(body)
    except ValidationError:
        raise Refused(422, "invalid_request", "The request body is not valid.") from None
