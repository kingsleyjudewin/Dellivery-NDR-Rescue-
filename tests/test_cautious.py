"""Guards for the wrong writes found by the hard test. The wording here is new, not the test set's."""
import pytest

from app.agent import backup
from app.agent.rules import Understanding


def said(intent, day="none", slot="none"):
    return Understanding(intent=intent, day=day, day_of_month=None, slot=slot, question="none", language="en", abusive=False)


@pytest.mark.parametrize("intent", ["deny_order", "refuse"])
@pytest.mark.parametrize("text", ["not my order, my sister placed it, drop it on friday",
                                  "wo maine nahi liya, papa ne liya hai, parso shaam ko do"])
def test_a_return_that_also_names_a_time_is_asked_again(intent, text):
    assert backup.cautious(said(intent), text).intent == "unclear"


def test_a_return_the_model_gave_a_time_to_is_asked_again():
    assert backup.cautious(said("refuse", slot="morning"), "x").intent == "unclear"


def test_a_plain_return_and_other_requests_are_left_alone():
    assert backup.cautious(said("deny_order"), "we never placed any order").intent == "deny_order"
    assert backup.cautious(said("reschedule", "tomorrow"), "tomorrow").intent == "reschedule"

