"""Removes keys, chat link tokens, phone numbers, long digit runs, emails, and the names and addresses held for
cases from every log line, tracebacks included."""
import logging
import re

from app.agent import private
from app.agent.privacy import HANDLE, LONG_NUMBER

DIGITS = re.compile(r"\d{6,}")
# The server logs each request path, and a chat link's token opens that conversation.
CHAT_LINK = re.compile(r"(/(?:api/chat|c)/)[^\s/?\"]+")
VOICE_CALL = re.compile(r"(/call/)(?!answer|decline)[^\s/?\"]+")  # lets its holder speak as the customer
_secrets: set[str] = set()
HELD_LIMIT = 5000  # the newest names and address lines; older ones have left every running request
_held: dict[str, None] = {}
_held_pattern: re.Pattern | None = None


def hold(*values: str | None) -> None:
    """Remember a customer's name or address line, so that no later log line repeats it, whole or word by word."""
    global _held_pattern
    for value in values:
        if not value or len(value) < 3:
            continue
        for part in (value.lower(), *private.held_words(value)):
            if part not in _held:
                _held[part] = None
                _held_pattern = None
    while len(_held) > HELD_LIMIT:
        del _held[next(iter(_held))]


def _without_held(text: str) -> str:
    global _held_pattern
    if not _held:
        return text
    if _held_pattern is None:
        longest_first = "|".join(map(re.escape, sorted(_held, key=len, reverse=True)))
        _held_pattern = re.compile(rf"(?<!\w)(?:{longest_first})(?!\w)", re.IGNORECASE)
    return _held_pattern.sub("[held]", text)


def hide(secret: str) -> None:
    """Remember a key so it is removed from any later log line."""
    _secrets.add(secret)


def redact(text: str) -> str:
    text = CHAT_LINK.sub(r"\1[token]", text)  # first: a secret replaced inside the path would hide it
    text = VOICE_CALL.sub(r"\1[token]", text)
    for secret in _secrets:
        text = text.replace(secret, "[key]")
    text = _without_held(HANDLE.sub("[email]", text))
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
