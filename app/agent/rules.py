"""Every business decision. Pure: no database, network or clock."""
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Understanding(BaseModel):
    """What the customer's message means. Produced by the LLM, or locally by the privacy gate."""

    model_config = ConfigDict(extra="forbid")
    intent: Literal["reschedule", "pay_online", "refuse", "deny_order", "fix_address", "yes", "no",
                    "wants_offer", "opt_out", "abuse", "off_topic", "question", "wants_human",
                    "reports_fraud", "payment_failed", "unclear"]
    day: Literal["today", "tomorrow", "day_after_tomorrow", "in_3_days", "later",
                 "mon", "tue", "wed", "thu", "fri", "sat", "sun", "date", "none"]
    day_of_month: int | None
    slot: Literal["morning", "afternoon", "evening", "any", "none"]
    question: Literal["what_order", "amount", "who_are_you", "why_failed", "when", "other", "none"]
    language: Literal["en", "hi", "hinglish", "ta", "unknown"]
    abusive: bool
