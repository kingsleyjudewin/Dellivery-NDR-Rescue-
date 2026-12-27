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
    groq_api_key: str = ""  # optional second model provider
    eval_enabled: bool = False
    eval_budget_seconds: float = 70
    tms_keys_dedupe: bool = True
    # The worker
    worker_enabled: bool = False
    tms_api_key: str = ""  # the desk's own key, whose NDRs the worker sweeps
    pilot_brands: tuple[str, ...] = ()  # empty: every brand
    backlog_max_cases: int = 10  # places that failures over a day old may use
    max_open_cases: int = 50
    quiet_hours: tuple[int, int] | None = None  # IST hours with no new messages, such as (21, 9). Off by default
    reminder_minutes: int = 45
    handoff_minutes: int = 90
    # The desk and the chat page: off unless both are set
    desk_password: str = ""
    reviewer_password: str = ""  # a public, limited desk login; off when empty
    cookie_secret: str = ""
    hook_secret: str = ""  # the webhook is off without it
    # The browser voice call (Sarvam). Off by default
    voice_enabled: bool = False
    sarvam_api_key: str = ""  # stays on the server
    voice_tool_token: str = ""  # the voice agent's tool must send it
    sarvam_org_id: str = ""
    sarvam_workspace_id: str = ""
    sarvam_app_id: str = ""
    sarvam_app_version: str = ""  # empty: the latest committed version

    @property
    def voice_ready(self) -> bool:
        return bool(self.voice_enabled and self.desk_enabled and self.sarvam_api_key and self.voice_tool_token
                    and self.sarvam_org_id
                    and self.sarvam_workspace_id and self.sarvam_app_id)

    @property
    def desk_enabled(self) -> bool:
        return bool(self.desk_password and self.cookie_secret)


def _hours(text: str) -> tuple[int, int] | None:
    if not text:
        return None
    start, end = (int(part) for part in text.split("-"))
    if not (0 <= start < 24 and 0 <= end < 24 and start != end):
        raise RuntimeError("QUIET_HOURS must look like 21-9")
    return start, end


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    def value(name: str, default: str = "") -> str:
        return env.get(name, "").strip() or default

    missing = [name for name in REQUIRED if not value(name)]
    if missing:
        raise RuntimeError(f"Missing required setting(s): {', '.join(missing)}")
    if "-pooler." in value("DATABASE_URL"):  # the worker's lock needs a session of its own
        raise RuntimeError("DATABASE_URL must be the direct connection string, not the pooled one")
    worker = value("WORKER_ENABLED").lower() == "true"
    if worker and not value("TMS_API_KEY"):
        raise RuntimeError("Missing required setting(s): TMS_API_KEY")
    return Settings(
        worker_enabled=worker, tms_api_key=value("TMS_API_KEY"),
        pilot_brands=tuple(b.strip() for b in value("PILOT_BRANDS").split(",") if b.strip()),
        max_open_cases=int(value("MAX_OPEN_CASES", "50")), backlog_max_cases=int(value("BACKLOG_MAX_CASES", "10")),
        quiet_hours=_hours(value("QUIET_HOURS")),
        reminder_minutes=int(value("REMINDER_MINUTES", "45")), handoff_minutes=int(value("HANDOFF_MINUTES", "90")),
        desk_password=value("DESK_PASSWORD"), reviewer_password=value("REVIEWER_PASSWORD"), cookie_secret=value("COOKIE_SECRET"), hook_secret=value("HOOK_SECRET"),
        voice_enabled=value("VOICE_ENABLED").lower() == "true", sarvam_api_key=value("SARVAM_API_KEY"),
        voice_tool_token=value("VOICE_TOOL_TOKEN"),
        sarvam_org_id=value("SARVAM_ORG_ID"), sarvam_workspace_id=value("SARVAM_WORKSPACE_ID"),
        sarvam_app_id=value("SARVAM_APP_ID"), sarvam_app_version=value("SARVAM_APP_VERSION"),
        database_url=value("DATABASE_URL"), llm_api_key=value("LLM_API_KEY"),
        encryption_key=value("ENCRYPTION_KEY"), pii_pepper=value("PII_PEPPER"), desk_contact=value("DESK_CONTACT"),
        tms_base_url=value("TMS_BASE_URL", DEFAULT_TMS_URL), llm_model=value("LLM_MODEL", DEFAULT_MODEL), groq_api_key=value("GROQ_API_KEY"),
        eval_enabled=value("EVAL_ENDPOINTS_ENABLED").lower() == "true",
        eval_budget_seconds=float(value("EVAL_BUDGET_SECONDS", "70")),
        tms_keys_dedupe=value("TMS_KEYS_DEDUPE", "true").lower() != "false")
