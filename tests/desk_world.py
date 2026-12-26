"""The whole app with a desk tenant, a fake TMS and a scripted LLM."""
import asyncio
import json
import random
import re
from contextlib import contextmanager
from pathlib import Path

import httpx
import psycopg
import yaml
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import main
from app.tms.limiter import Limiter
from tests.fake_tms import FakeTms

KEY = "fake-tms-key-for-desk-tests"
PASSWORD = "desk-password-123"
SPEC = yaml.safe_load((Path(__file__).parents[1] / "docs/architecture/openapi.yaml").read_text())
LABELS = {"tomorrow evening": ("reschedule", "tomorrow", "evening"), "tomorrow morning": ("reschedule", "tomorrow", "morning"),
          "send it back": ("refuse", "none", "none"), "pay online": ("pay_online", "none", "none"),
          "useless people": ("abuse", "none", "none"), "I want a person": ("wants_human", "none", "none")}


def llm(delay: float):
    async def handler(request):
        await asyncio.sleep(random.random() * delay)
        text = json.loads(request.content)["contents"][0]["parts"][0]["text"]
        said = re.findall(r"<message>([^<]*)</message>", text)[-1]
        intent, day, slot = LABELS.get(said, ("unclear", "none", "none"))
        label = {"intent": intent, "day": day, "day_of_month": None, "slot": slot, "question": "none",
                 "language": "en", "abusive": False}
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(label)}]}}]})
    return httpx.MockTransport(handler)


class World:
    def __init__(self, client, fake, url):
        self.client, self.fake, self.url = client, fake, url
        self.numbers = 0

    def rows(self, sql, args=()):
        with psycopg.connect(self.url, autocommit=True) as conn:
            return conn.execute(sql, args).fetchall()

    def add(self, reason="CUSTOMER_NOT_REACHABLE", **ndr) -> str:
        self.numbers += 1
        awb = f"AWB{self.numbers:03d}"
        customer = {"name": "Test Customer", "phone": f"9{self.numbers:09d}", "preferred_language": "en"}
        self.fake.add(awb, reason, **({"customer": customer} | ndr))  # a test may give its own customer
        return awb

    def start(self, reason="CUSTOMER_NOT_REACHABLE", key=KEY, **ndr) -> str:
        response = self.client.post("/api/eval/conversations", json={"awb": self.add(reason, **ndr), "tms_api_key": key})
        assert response.status_code == 200, response.text
        return response.json()["conversation_id"]

    def say(self, case, *texts) -> list:
        for text in texts:
            response = self.client.post(f"/api/eval/conversations/{case}/messages", json={"text": text})
            assert response.status_code == 200, response.text
        return [m["text"] for m in response.json()["messages"]]

    def login(self, name="Asha", password=PASSWORD):
        return self.client.post("/api/desk/login", json={"operator": name, "password": password})

    def desk(self, case, verb, body=None):
        return self.client.post(f"/api/desk/cases/{case}/{verb}", json=body)


@contextmanager
def desk_world(url, monkeypatch, delay: float = 0, **env):
    values = {"DATABASE_URL": url, "LLM_API_KEY": "fake-llm-key-for-tests", "PII_PEPPER": "fake-pepper-for-tests", "ENCRYPTION_KEY": Fernet.generate_key().decode(),
              "DESK_CONTACT": "the help desk", "EVAL_ENDPOINTS_ENABLED": "true", "TMS_API_KEY": KEY,
              "DESK_PASSWORD": PASSWORD, "COOKIE_SECRET": "cookie-secret-value"} | env
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(main, "Limiter", lambda limit=None: Limiter(limit=10**6))
    fake = FakeTms(key=KEY)
    with TestClient(main.create_app(fake.transport(), llm(delay)), raise_server_exceptions=False) as client:
        yield World(client, fake, url)


def conforms(value, schema, where="body") -> list[str]:
    """Required fields, types and enums of openapi.yaml."""
    if "$ref" in schema:
        schema = SPEC["components"]["schemas"][schema["$ref"].split("/")[-1]]
    if "allOf" in schema:
        return [p for part in schema["allOf"] for p in conforms(value, part, where)]
    if value is None:
        return [] if schema.get("nullable") else [f"{where} is null"]
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
    if kind and not isinstance(value, types[kind]):
        return [f"{where} is not {kind}"]
    problems = [f"{where}.{n} missing" for n in schema.get("required", []) if n not in value]
    for name, inner in schema.get("properties", {}).items():
        if isinstance(value, dict) and name in value:
            problems += conforms(value[name], inner, f"{where}.{name}")
    if kind == "array":
        problems += [p for i, item in enumerate(value) for p in conforms(item, schema["items"], f"{where}[{i}]")]
    if "enum" in schema and value not in schema["enum"]:
        problems.append(f"{where}={value!r} not allowed")
    return problems


def response_schema(path: str, method: str) -> dict:
    return SPEC["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]
