from datetime import date

import pytest
import yaml

from app.agent.replies import LANGUAGES, TEMPLATES, load_templates, render

OFFER_WORDS = ["discount", "refund", "free", "cashback", "compensation", "डिस्काउंट", "छूट", "रिफंड", "रिफ़ंड",
               "मुफ्त", "मुफ़्त", "தள்ளுபடி", "இலவச"]
VALUES = {"brand": "Plum", "date": date(2026, 12, 28), "slot": "evening", "item": "Kurta", "amount": 399,
          "line1": "Flat 1", "landmark": "the park", "pincode": "560001", "city": "Pune",
          "desk_contact": "the desk"}


def test_no_reply_offers_a_discount_refund_or_free_delivery():
    found = [(name, word) for name, wording in TEMPLATES.items() for text in wording.values()
             for word in OFFER_WORDS if word in text.lower()]
    assert not found


def test_every_template_renders_in_every_language():
    from app.agent.replies import PLACEHOLDERS
    for name, needed in PLACEHOLDERS.items():
        for language in LANGUAGES:
            text = render(name, language, {key: VALUES[key] for key in needed})
            assert text and "{" not in text


def test_a_date_is_written_in_full():
    params = {"date": date(2026, 12, 28), "slot": "evening"}
    assert render("confirm_slot", "en", params) == "Monday 28 December, evening. Is that correct?"
    assert render("confirm_slot", "hinglish", params) == "Somvar 28 December, shaam. Sahi hai?"


def test_missing_or_extra_values_are_refused():
    with pytest.raises(ValueError):
        render("confirm_slot", "en", {"date": date(2026, 12, 28)})
    with pytest.raises(ValueError):
        render("unclear", "en", {"brand": "Plum"})


@pytest.mark.parametrize("break_it, message", [
    (lambda t: t["opening"].pop("ta"), "opening: no ta"),
    (lambda t: t["confirm_slot"].update(hi="{date}?"), "confirm_slot: wrong placeholders in hi"),
    (lambda t: t.pop("done_address"), "done_address: missing"),
])
def test_startup_fails_on_broken_wording(tmp_path, break_it, message):
    templates = {name: dict(wording) for name, wording in TEMPLATES.items()}
    break_it(templates)
    broken = tmp_path / "replies.yaml"
    broken.write_text(yaml.safe_dump(templates, allow_unicode=True))
    with pytest.raises(RuntimeError, match=message):
        load_templates(broken)
