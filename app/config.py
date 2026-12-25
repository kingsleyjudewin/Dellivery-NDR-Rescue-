"""Settings from the environment. Only what the current code uses is read (09)."""
import os
from collections.abc import Mapping
from dataclasses import dataclass

from app.agent.understand import DEFAULT_MODEL

REQUIRED = ("DATABASE_URL", "LLM_API_KEY", "ENCRYPTION_KEY", "PII_PEPPER", "DESK_CONTACT")
DEFAULT_TMS_URL = "https://d2fx6o52qv8n2b.cloudfront.net"


@dataclass(frozen=True, repr=False)  # no repr: it would print the secrets
class Settings:
    database_url: str
    llm_api_key: str
    encryption_key: str
    pii_pepper: str
    desk_contact: str
    tms_base_url: str = DEFAULT_TMS_URL
    llm_model: str = DEFAULT_MODEL
    eval_enabled: bool = False
    eval_budget_seconds: float = 50
    tms_keys_dedupe: bool = True


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    def value(name: str, default: str = "") -> str:
        return env.get(name, "").strip() or default

    missing = [name for name in REQUIRED if not value(name)]
    if missing:
        raise RuntimeError(f"Missing required setting(s): {', '.join(missing)}")
    return Settings(
        database_url=value("DATABASE_URL"), llm_api_key=value("LLM_API_KEY"),
        encryption_key=value("ENCRYPTION_KEY"), pii_pepper=value("PII_PEPPER"), desk_contact=value("DESK_CONTACT"),
        tms_base_url=value("TMS_BASE_URL", DEFAULT_TMS_URL), llm_model=value("LLM_MODEL", DEFAULT_MODEL),
        eval_enabled=value("EVAL_ENDPOINTS_ENABLED").lower() == "true",
        eval_budget_seconds=float(value("EVAL_BUDGET_SECONDS", "50")),
        tms_keys_dedupe=value("TMS_KEYS_DEDUPE", "true").lower() != "false")
