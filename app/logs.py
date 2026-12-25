"""Removes keys, chat link tokens, phone numbers and long digit runs from every log line, tracebacks included."""
import logging
import re

from app.agent.privacy import LONG_NUMBER

DIGITS = re.compile(r"\d{6,}")
# The server logs each request path, and a chat link's token opens that conversation.
CHAT_LINK = re.compile(r"(/(?:api/chat|c)/)[^\s/?\"]+")
_secrets: set[str] = set()


def hide(secret: str) -> None:
    """Remember a key so it is removed from any later log line."""
    _secrets.add(secret)


def redact(text: str) -> str:
    text = CHAT_LINK.sub(r"\1[token]", text)  # first: a secret replaced inside the path would hide it
    for secret in _secrets:
        text = text.replace(secret, "[key]")
    return DIGITS.sub("[number]", LONG_NUMBER.sub("[number]", text))


class Redacting(logging.Formatter):
    def __init__(self, inner: logging.Formatter | None = None):
        super().__init__()
        # No timestamp: the host adds one, and it would be mistaken for a phone number.
        self.inner = inner or logging.Formatter("%(levelname)s %(name)s %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        return redact(self.inner.format(record))


def setup() -> None:
    """Call once at startup: wraps whatever handlers exist, and gives the app's own logs one."""
    own = logging.getLogger("app")
    if not own.handlers:
        own.addHandler(logging.StreamHandler())
    own.setLevel(logging.INFO)
    for name in ("", "app", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not isinstance(handler.formatter, Redacting):
                handler.setFormatter(Redacting(handler.formatter))
    logging.getLogger("httpx").setLevel(logging.WARNING)  # it logs URLs, which hold the AWB
