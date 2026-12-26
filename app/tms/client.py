"""All HTTP to the TMS. Response shapes are in docs/architecture/TMS_FINDINGS.md.

Reads retry here. Writes are sent once per call: the retry rules for them are in writer.py.
"""
import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx

log = logging.getLogger("app.tms")

ACTION_PATHS = {"reattempt": "reattempt", "address": "address", "prepaid": "payment-mode", "rto": "rto", "opt_out": "opt-out"}
PINCODE_CACHE_SECONDS = 24 * 3600


class TmsError(Exception):
    pass


class TmsKeyRefused(TmsError):
    pass


class TmsUnavailable(TmsError):
    pass


@dataclass(frozen=True)
class Answer:
    status: int | None  # None: no answer at all, so we cannot know what happened
    data: dict = field(default_factory=dict)
    retry_after: float = 0

    @property
    def ok(self) -> bool:
        return self.status is not None and 200 <= self.status < 300

    @property
    def retryable(self) -> bool:
        return self.status is None or self.status == 429 or self.status >= 500

    @property
    def code(self) -> str:
        error = self.data.get("error")
        return error.get("code", "") if isinstance(error, dict) else ""


def backoff(attempt: int) -> float:
    return random.uniform(0, min(8.0, 0.5 * 2**attempt))


def new_http_client(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(10, connect=3),
                             limits=httpx.Limits(max_connections=10), transport=transport)


class TmsClient:
    """The TMS as seen with one API key."""

    pincode_cache: dict[tuple[str, str], tuple[float, bool, str | None]] = {}

    def __init__(self, http: httpx.AsyncClient, tenant: str, key: str, limiter, sleep=asyncio.sleep, clock=time.monotonic,
                 background=False):
        self.http, self.tenant, self.limiter = http, tenant, limiter
        self.background = background  # worker calls: they get at most 12 a minute of the key
        self.sleep, self.clock = sleep, clock
        self._headers = {"Authorization": f"Bearer {key}"}

    async def send(self, method: str, path: str, name: str, deadline: float, background=False, can_wait=False,
                   **request) -> Answer:
        """One attempt. `name` is what gets logged: it never holds an AWB, key or body."""
        background = background or self.background
        if not await self.limiter.acquire(self.tenant, deadline, background, can_wait):
            return Answer(429, retry_after=self.limiter.wait_time(self.tenant, background, can_wait))  # not sent
        headers = self._headers | request.pop("headers", {})
        started = self.clock()
        try:
            async with asyncio.timeout(10):
                response = await self.http.request(method, path, headers=headers, **request)
        except (httpx.HTTPError, TimeoutError):
            answer = Answer(None)
        else:
            answer = self._read_response(response)
        log.info("tms %s %s status=%s ms=%d", method, name, answer.status, (self.clock() - started) * 1000)
        return answer

    def _read_response(self, response: httpx.Response) -> Answer:
        try:
            data = response.json()
        except ValueError:  # a 2xx we cannot read is not an answer
            return Answer(None if response.is_success else response.status_code)
        retry_after = 0.0
        if response.status_code == 429:
            retry_after = float(response.headers.get("retry-after") or 60)
            self.limiter.pause(self.tenant, retry_after)
        return Answer(response.status_code, data if isinstance(data, dict) else {}, retry_after)

    async def _read(self, path: str, name: str, deadline: float, background=False, **request) -> Answer:
        attempt = 0
        while True:
            answer = await self.send("GET", path, name, deadline, background, **request)
            if answer.status in (401, 403):
                raise TmsKeyRefused()
            if not answer.retryable:
                return answer
            wait = answer.retry_after or backoff(attempt)
            if self.clock() + wait >= deadline:
                raise TmsUnavailable()
            await self.sleep(wait)
            attempt += 1

    async def get_ndr(self, awb: str, deadline: float) -> dict | None:
        """The latest NDR for the AWB, or None."""
        answer = await self._read("/v1/ndr", "/v1/ndr", deadline, params={"awb": awb})
        if not answer.ok:
            raise TmsUnavailable()
        return max(answer.data.get("data", []), key=lambda ndr: ndr["attempted_at"], default=None)

    async def get_open_ndrs(self, page: int, deadline: float) -> tuple[list[dict], int | None]:
        """One page of the open NDRs, and the next page's number."""
        answer = await self._read("/v1/ndr", "/v1/ndr", deadline, params={"status": "open", "page": page, "per_page": 50})
        if not answer.ok:
            raise TmsUnavailable()
        return answer.data.get("data", []), answer.data.get("next_page")

    async def get_shipment(self, awb: str, deadline: float, background=False, can_wait=False) -> dict | None:
        answer = await self._read(f"/v1/shipments/{quote(awb, safe='')}", "/v1/shipments/{awb}", deadline, background,
                                  can_wait=can_wait)
        if answer.status == 404:
            return None
        if not answer.ok:
            raise TmsUnavailable()
        return answer.data

    async def get_pincode(self, pincode: str, deadline: float) -> bool:
        """Whether the TMS delivers there. Answers are cached for a day; errors are not."""
        cached = self.pincode_cache.get((self.tenant, pincode))
        if cached and cached[0] > self.clock():
            return cached[1]
        answer = await self._read(f"/v1/pincodes/{quote(pincode, safe='')}", "/v1/pincodes/{pincode}", deadline)
        if not answer.ok:
            raise TmsUnavailable()
        served = bool(answer.data.get("serviceable"))
        city = str(answer.data.get("city") or "").strip() or None
        self.pincode_cache[(self.tenant, pincode)] = (self.clock() + PINCODE_CACHE_SECONDS, served, city)
        return served

    def city_of(self, pincode: str) -> str | None:
        """The city the last lookup named, if it named one."""
        cached = self.pincode_cache.get((self.tenant, pincode))
        return cached[2] if cached else None

    async def post_action(self, awb: str, action: str, content: bytes, key: str, deadline: float, background=False) -> Answer:
        path = ACTION_PATHS[action]
        return await self.send("POST", f"/v1/shipments/{quote(awb, safe='')}/{path}", f"/v1/shipments/{{awb}}/{path}",
                               deadline, background, content=content,
                               headers={"Idempotency-Key": key, "Content-Type": "application/json"})
