import json
import logging

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app import logs
from app.main import create_app
from tests.fake_tms import FakeTms

KEY = "tms-secret-key-abc123"
LLM_KEY = "llm-secret-key-xyz789"
LABEL = {"intent": "reschedule", "day": "tomorrow", "day_of_month": None, "slot": "evening",
         "question": "none", "language": "en", "abusive": False}


def llm(_request):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(LABEL)}]}}]})


@pytest.fixture
def setup(empty_database, monkeypatch):
    for name, value in {"DATABASE_URL": empty_database, "LLM_API_KEY": LLM_KEY, "PII_PEPPER": "pepper",
                        "ENCRYPTION_KEY": Fernet.generate_key().decode(), "DESK_CONTACT": "the help desk",
                        "EVAL_ENDPOINTS_ENABLED": "true", "EVAL_BUDGET_SECONDS": "2"}.items():
        monkeypatch.setenv(name, value)
    fake = FakeTms(key=KEY)
    fake.add("AWB1")
    return empty_database, fake


def client_for(fake):
    return TestClient(create_app(fake.transport(), httpx.MockTransport(llm)), raise_server_exceptions=False)


def start(client, awb="AWB1", key=KEY):
    return client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})


def say(client, conversation_id, text):
    return client.post(f"/api/eval/conversations/{conversation_id}/messages", json={"text": text})


def texts(response):
    assert response.status_code == 200, response.text
    return [m["text"] for m in response.json()["messages"]]


def test_a_whole_conversation(setup):
    _, fake = setup
    with client_for(fake) as client:
        started = start(client)
        assert len(texts(started)) == 2
        case = started.json()["conversation_id"]
        # "Is that correct?", or on a Saturday the Sunday offer: both name the date to confirm
        assert "December, evening" in texts(say(client, case, "please come tomorrow evening"))[0]
        assert "Booked" in texts(say(client, case, "yes"))[0] and fake.booked() == 1
        assert len(texts(say(client, case, "STOP"))) == 1
        assert texts(say(client, case, "STOP")) == [] and texts(say(client, case, "hello")) == []


def error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()["error"]
    assert set(body) == {"code", "message", "request_id"} and body["code"] == code


def test_every_error_has_the_documented_status_and_shape(setup):
    _, fake = setup
    with client_for(fake) as client:
        error(start(client, key="wrong-key"), 401, "key_refused")
        error(start(client, awb="NOPE"), 404, "awb_not_found")
        error(say(client, "00000000-0000-0000-0000-000000000000", "hi"), 404, "conversation_not_found")
        error(say(client, "not-an-id", "hi"), 404, "conversation_not_found")
        case = start(client).json()["conversation_id"]
        for bad in ("", "   ", "x" * 2001):
            error(say(client, case, bad), 422, "invalid_request")
        assert say(client, case, "क" * 2000).status_code == 200
        error(client.post("/api/eval/conversations", content=b"x" * 20_000), 422, "too_large")
        error(client.post("/api/eval/conversations", content=b"{"), 422, "invalid_request")
        fake.read_faults.extend(["500"] * 1000)
        error(start(client), 503, "tms_unavailable")


def test_disabled_endpoints_look_absent(setup, monkeypatch):
    _, fake = setup
    monkeypatch.setenv("EVAL_ENDPOINTS_ENABLED", "false")
    with client_for(fake) as client:
        error(start(client), 404, "not_found")
        error(client.post("/api/eval/conversations", content=b"junk"), 404, "not_found")
    assert fake.calls == []


def test_one_address_gets_600_requests_a_minute(setup):
    _, fake = setup
    with client_for(fake) as client:
        codes = [say(client, "not-an-id", "hi").status_code for _ in range(601)]
    assert codes == [404] * 600 + [429]


def test_the_tms_key_is_encrypted_and_never_shown(setup, caplog):
    import psycopg
    url, fake = setup
    bad_keys = ["sh ort-" + KEY, KEY + "\n", "चाबी" + KEY]
    with caplog.at_level(logging.DEBUG), client_for(fake) as client:
        responses = [start(client), start(client, awb="NOPE"), *(start(client, key=k) for k in bad_keys),
                     client.post("/api/eval/conversations", json={"tms_api_key": KEY}),
                     start(client, key="another-refused-key")]
        case = responses[0].json()["conversation_id"]
        responses.append(say(client, case, "please come tomorrow evening"))
        fake.write_faults.extend(["500"] * 1000)
        responses.append(say(client, case, "yes"))
    seen = caplog.text + "".join(r.text for r in responses)
    assert KEY not in seen and LLM_KEY not in seen and "another-refused-key" not in seen
    with psycopg.connect(url) as conn:
        dump = "".join(str(conn.execute(f"SELECT * FROM {t}").fetchall())
                       for t in ("tenants", "ndrs", "cases", "messages", "tms_writes", "events", "llm_calls"))
        rows = conn.execute("SELECT label, key_expires_at > now() + interval '6 days' FROM tenants").fetchall()
    assert KEY not in dump and "9000000001" not in dump and "Test Customer" not in dump
    assert rows == [("eval", True)]  # the refused key left nothing behind


def test_log_lines_lose_keys_and_numbers():
    logs.hide("hidden-key-value")
    line = logs.redact("key hidden-key-value phone +91 90000-00001 pin 560038 status=200 ms=42")
    assert line == "key [key] phone [number] pin [number] status=200 ms=42"


def test_a_traceback_is_redacted_too():
    logs.hide("hidden-key-value")
    try:
        raise ValueError("Bearer hidden-key-value for 9000000001")
    except ValueError:
        import sys
        record = logging.LogRecord("app", logging.ERROR, "", 0, "failed", (), sys.exc_info())
    out = logs.Redacting().format(record)
    assert "Traceback" in out and "hidden-key-value" not in out and "9000000001" not in out
