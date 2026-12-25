"""A small TMS caller for the probe and live-test scripts (not used by the app).

Keeps under the rate limit, records every call, and keeps the sandbox key in .env.
Writes go only to test NDRs that these scripts create.
"""
import os
import time
from collections import deque
from pathlib import Path

import httpx

ROOT = Path(__file__).parents[1]
BASE = os.environ.get("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")
PER_MINUTE = 27


def env_value(name: str) -> str | None:
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip()
    return None


def tenant_key(name: str) -> str:
    """Reuse the sandbox tenant stored in .env, or create one (at most 5 are allowed in total)."""
    if key := env_value(name):
        return key
    used = sum(line.startswith("TMS_SANDBOX_") or line.startswith("TMS_API_KEY=") for line in (ROOT / ".env").read_text().splitlines())
    if used >= 5:
        raise SystemExit("Already created 5 sandbox tenants")
    response = httpx.post(f"{BASE}/v1/sandbox/tenants", json={"name": "dellivery-rescue-test"}, timeout=30)
    response.raise_for_status()
    body = response.json()
    key = body.get("api_key") or body.get("key") or body.get("token")
    if not key:
        raise SystemExit(f"Unexpected tenant response fields: {sorted(body)}")
    with (ROOT / ".env").open("a") as env:
        env.write(f"{name}={key}\n")
    return key


class Sandbox:
    def __init__(self, key: str):
        self.client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(20, connect=5))
        self.auth = {"Authorization": f"Bearer {key}"}
        self.sent: deque[float] = deque()
        self.log: list[dict] = []

    def call(self, method, path, body=None, headers=None, label="", auth=True):
        while len(self.sent) >= PER_MINUTE and time.monotonic() - self.sent[0] < 60:
            time.sleep(0.5)
        if len(self.sent) >= PER_MINUTE:
            self.sent.popleft()
        self.sent.append(time.monotonic())
        started = time.monotonic()
        entry = {"label": label, "method": method, "path": path, "request": body, "request_headers": headers or {}}
        try:
            response = self.client.request(method, path, json=body, headers={**(self.auth if auth else {}), **(headers or {})})
            try:
                content = response.json()
            except ValueError:
                content = response.text[:500]
            keep = ("retry-after", "content-type", "idempotent-replay", "idempotency-replayed")
            entry |= {"status": response.status_code, "response": content,
                      "response_headers": {k: v for k, v in response.headers.items() if k.lower() in keep or "idempot" in k.lower() or "ratelimit" in k.lower()}}
        except httpx.HTTPError as error:
            entry |= {"status": None, "response": type(error).__name__}
        entry["ms"] = round((time.monotonic() - started) * 1000)
        self.log.append(entry)
        if entry["status"] == 429:
            time.sleep(float(entry["response_headers"].get("retry-after", 60)))
        return entry

    def retrying(self, method, path, body=None, headers=None, label="", tries=6):
        """Retry 429, 5xx and no-answer with the same request. Returns the last entry."""
        for attempt in range(tries):
            entry = self.call(method, path, body, headers, label)
            if entry["status"] not in (None, 429) and entry["status"] < 500:
                break
            time.sleep(min(8, 0.5 * 2**attempt))
        return entry
