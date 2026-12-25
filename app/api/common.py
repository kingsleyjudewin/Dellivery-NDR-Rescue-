"""Reading a request and answering with an error, for every API."""
import time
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


async def limit(request: Request, limiter) -> None:
    address = request.client.host if request.client else "unknown"
    if not await limiter.acquire(address, time.monotonic()):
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
