"""Settings from the environment. Only what the current code uses is required."""
import os
from collections.abc import Mapping
from dataclasses import dataclass

REQUIRED = ("DATABASE_URL",)


@dataclass(frozen=True)
class Settings:
    database_url: str


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    missing = [name for name in REQUIRED if not env.get(name, "").strip()]
    if missing:
        raise RuntimeError(f"Missing required setting(s): {', '.join(missing)}")
    return Settings(database_url=env["DATABASE_URL"])
