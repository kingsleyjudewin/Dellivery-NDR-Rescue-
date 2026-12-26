"""Signed values: the desk cookie and the customer chat link."""
import hashlib
import hmac
import time

DESK_HOURS = 12


def _sign(secret: str, text: str) -> str:
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()


def make(secret: str, kind: str, value: str, expires: int = 0) -> str:
    body = f"{kind}|{expires}|{value}"
    return f"{body.encode().hex()}.{_sign(secret, body)}"


def fingerprint(secret: str, password: str) -> str:
    """Held in what the reviewer is given, so changing or removing the password ends it."""
    return hmac.new(secret.encode(), password.encode(), hashlib.sha256).hexdigest()


def read(secret: str, kind: str, token: str) -> str | None:
    """The signed value, or None if it was changed, is of another kind, or has expired."""
    try:
        encoded, signature = token.split(".", 1)
        body = bytes.fromhex(encoded).decode()
        found, expires, value = body.split("|", 2)
    except ValueError:
        return None
    if not hmac.compare_digest(signature.encode(), _sign(secret, body).encode()) or found != kind:
        return None
    return None if int(expires) and int(expires) < time.time() else value
