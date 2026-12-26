"""Encryption for stored secrets and personal data, and the phone hash. Never logs its inputs."""
import hashlib
import hmac
import json
import re

from cryptography.fernet import Fernet

from app import logs


def _hold(value) -> None:
    """Customer details pass through here, so this is where the log filter learns them."""
    if isinstance(value, dict):
        logs.hold(value.get("name"), value.get("line1"))


class Crypto:
    def __init__(self, encryption_key: str, pepper: str):
        self._fernet = Fernet(encryption_key.encode())
        self._pepper = pepper.encode()

    def encrypt(self, value) -> bytes:
        _hold(value)
        return self._fernet.encrypt(json.dumps(value, ensure_ascii=False).encode())

    def decrypt(self, data: bytes):
        value = json.loads(self._fernet.decrypt(bytes(data)))
        _hold(value)
        return value

    def phone_hash(self, phone: str) -> str:
        """The same number gives the same hash with or without +91, spaces or hyphens."""
        digits = re.sub(r"\D", "", phone)[-10:]
        return hmac.new(self._pepper, digits.encode(), hashlib.sha256).hexdigest()
