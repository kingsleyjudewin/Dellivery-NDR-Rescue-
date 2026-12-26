"""Log lines lose emails, and the names and addresses held for a case. Read from the app's real log handler."""
import io
import logging

import pytest

from app import logs
from tests.desk_world import desk_world

NAME, LINE1 = "Meenakshi Sundaram", "27 Kamaraj Salai"
TYPED = "Flat 9, Rosewood Enclave, near Lotus Pond, 560038"


@pytest.fixture(autouse=True)
def fresh_filter(monkeypatch):
    """Other tests register one-letter "secrets" in this process; a real key is never that short."""
    monkeypatch.setattr(logs, "_secrets", set())
    monkeypatch.setattr(logs, "_held", {})
    monkeypatch.setattr(logs, "_held_pattern", None)


@pytest.fixture
def written():
    """What the app's own handler really writes, formatter and all."""
    def capture():
        handler = logging.getLogger("app").handlers[0]
        buffer = io.StringIO()
        old = handler.setStream(buffer)
        restore.append((handler, old))
        return buffer
    restore = []
    yield capture
    for handler, old in restore:
        handler.setStream(old)


def test_emails_are_masked():
    assert logs.redact("sent to meena.s+x@example.co.in today") == "sent to [email] today"


def test_held_names_and_addresses_are_masked_in_real_log_output(empty_database, monkeypatch, written):
    with desk_world(empty_database, monkeypatch) as world:
        case = world.start(reason="ADDRESS_ISSUE", customer={"name": NAME, "phone": "9000000001", "preferred_language": "en"},
                           address={"line1": LINE1, "city": "Bengaluru", "pincode": "560038"})
        world.say(case, TYPED)
        output = written()
        try:
            raise ValueError(f"row ({NAME.upper()}, {LINE1}, Flat 9, Rosewood Enclave, Lotus Pond)")
        except ValueError:
            logging.getLogger("app.worker").exception("case failed for Meenakshi at %s, meena@example.com", LINE1)
    line = output.getvalue()
    assert "case failed" in line and "Traceback" in line
    for held in ("meenakshi", "sundaram", "kamaraj", "rosewood", "lotus", "example.com"):
        assert held not in line.lower(), (held, line)


def test_ordinary_log_words_survive(empty_database, monkeypatch, written):
    with desk_world(empty_database, monkeypatch) as world:
        world.start()  # the held name is "Test Customer" at "1, Test Road"
        output = written()
        logging.getLogger("app.tms").info("tms GET /v1/shipments/{awb} status=200 ms=42 road customer")
    assert output.getvalue().strip() == "INFO app.tms tms GET /v1/shipments/{awb} status=200 ms=42 road customer"
