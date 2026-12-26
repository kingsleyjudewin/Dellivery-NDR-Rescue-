"""Approved wording from replies.yaml. The LLM never writes a reply."""
from datetime import date
from pathlib import Path
from string import Formatter

import yaml

FILE = Path(__file__).parents[2] / "docs" / "architecture" / "replies.yaml"
LANGUAGES = ("en", "hi", "hinglish", "ta")

# Every template the code may use, grouped by the values it must show.
_REQUIRED = {
    (): "ask_day_slot ask_day ask_slot ask_address ask_line1 ask_landmark ask_pincode ask_city ask_cod ask_refused "
        "confirm_prepaid confirm_return confirm_not_ordered bad_pincode done_address done_prepaid done_return done_opt_out "
        "write_unknown no_offer to_desk unclear ask_change ask_stop being_returned no_booking address_unchanged "
        "why_CUSTOMER_NOT_REACHABLE why_FUTURE_DELIVERY_REQUESTED why_ADDRESS_ISSUE why_CUSTOMER_REFUSED "
        "why_COD_NOT_READY weekday_mon weekday_tue weekday_wed weekday_thu weekday_fri weekday_sat weekday_sun "
        "month_1 month_2 month_3 month_4 month_5 month_6 month_7 month_8 month_9 month_10 month_11 month_12 "
        "slot_morning slot_afternoon slot_evening",
    ("brand",): "opening opening_apologetic off_topic reminder",
    ("date", "slot"): "confirm_slot offer_sunday offer_window offer_slot_passed done_reattempt",
    ("line1", "landmark", "city", "pincode"): "confirm_address your_address",
    ("pincode",): "pincode_not_served",
    ("date",): "sunday_ask_slot",
    ("brand", "item", "amount"): "answer_order",
    ("desk_contact",): "polite_close desk_contact",
}
PLACEHOLDERS = {name: set(values) for values, names in _REQUIRED.items() for name in names.split()}


def placeholders(text: str) -> set[str]:
    return {field for _, field, _, _ in Formatter().parse(text) if field}


def load_templates(path: Path = FILE) -> dict[str, dict[str, str]]:
    """Raises if a template, a language or a placeholder is missing."""
    templates = yaml.safe_load(path.read_text())
    problems = [f"{name}: missing" for name in PLACEHOLDERS.keys() - templates.keys()]
    for name, wording in templates.items():
        for language in LANGUAGES:
            text = wording.get(language)
            if not text:
                problems.append(f"{name}: no {language}")
            elif placeholders(text) != PLACEHOLDERS.get(name):
                problems.append(f"{name}: wrong placeholders in {language}")
    if problems:
        raise RuntimeError("replies.yaml: " + "; ".join(sorted(problems)))
    return templates


TEMPLATES = load_templates()


def render(template: str, language: str, params: dict | None = None) -> str:
    """params must match the template's placeholders. A date and slot are written in the language."""
    params = dict(params or {})
    if set(params) != PLACEHOLDERS[template]:
        raise ValueError(f"{template} needs {sorted(PLACEHOLDERS[template])}, got {sorted(params)}")
    if "date" in params:
        params["date"] = full_date(params["date"], language)
    if "slot" in params:
        params["slot"] = TEMPLATES[f"slot_{params['slot']}"][language]
    return TEMPLATES[template][language].format(**params)


def full_date(day: date, language: str) -> str:
    """For example "Monday 28 December"."""
    weekday = TEMPLATES[f"weekday_{day.strftime('%a').lower()}"][language]
    return f"{weekday} {day.day} {TEMPLATES[f'month_{day.month}'][language]}"
