"""config/brands.yaml: tone, allowed actions and languages per brand. The restricted brand here is made up."""
import pytest

from app.agent import brands
from app.agent.replies import TEMPLATES
from tests.desk_world import desk_world

PILOT = ("Bewakoof", "Bombay Shaving Co", "Lenskart Lite", "Mamaearth", "Plum", "Snitch", "Sugar Cosmetics",
         "The Souled Store", "Wakefit", "boAt")
MADE_UP = {"brands": {"Test Brand": {"tone": "apologetic", "actions": ["reattempt"], "languages": ["hi", "en"]}}}


def test_every_pilot_brand_is_listed_and_keeps_everything():
    config = brands.load()
    for name in PILOT:
        assert name in config.named, name
        brand = config.of(name)
        assert (brand.tone, set(brand.actions), set(brand.languages)) == (
            "standard", {"reattempt", "address", "prepaid", "rto"}, {"en", "hi", "hinglish", "ta"}), name


def test_an_unknown_brand_or_a_missing_file_gets_the_safe_defaults(tmp_path):
    assert brands.load(tmp_path / "none.yaml").of("Anyone") == brands.Brand()
    assert brands.load().of("Never Heard Of") == brands.Brand()


@pytest.mark.parametrize("entry", [{"tone": "cheeky"}, {"actions": ["refund"]}, {"languages": ["fr"]},
                                   {"languages": []}, {"action": ["rto"]}])
def test_a_wrong_entry_stops_the_start(entry):
    with pytest.raises(ValueError):
        brands.parse({"brands": {"X": entry}})


@pytest.fixture
def world(empty_database, monkeypatch):
    monkeypatch.setattr(brands, "CONFIG", brands.parse(MADE_UP))
    with desk_world(empty_database, monkeypatch) as w:
        yield w


def begin(world, language="en", brand="Test Brand"):
    customer = {"name": "Test Customer", "phone": "9000000001", "preferred_language": language}
    case = world.start(brand=brand, customer=customer)
    return case, world.rows("SELECT language FROM cases WHERE id=%s", (case,))[0][0], [
        r[0] for r in world.rows("SELECT template FROM messages WHERE case_id=%s ORDER BY id", (case,))]


def test_the_tone_picks_between_approved_openings(world):
    _, language, templates = begin(world)
    assert language == "en" and templates[0] == "opening_apologetic"
    for wording in TEMPLATES["opening_apologetic"].values():
        assert "{brand}" in wording and "Dellivery" in wording


def test_a_language_the_brand_does_not_offer_becomes_its_first(world):
    case, language, _ = begin(world, language="ta")
    assert language == "hi"
    world.say(case, "சரி")  # Tamil is read, but the reply stays in an offered language
    assert world.rows("SELECT language FROM cases WHERE id=%s", (case,))[0][0] == "hi"


@pytest.mark.parametrize("ask", ["send it back", "new address: Flat 9, Rose Road, near park, 560038"])
def test_an_action_the_brand_does_not_allow_goes_to_the_desk_and_nothing_is_written(world, ask):
    case, _, _ = begin(world)
    assert world.say(case, ask) == [TEMPLATES["to_desk"]["en"]]
    assert world.rows("SELECT owner, handoff_reason FROM cases WHERE id=%s", (case,)) == [("human", "brand_not_allowed")]
    assert world.rows("SELECT count(*) FROM tms_writes") == [(0,)]


def test_an_allowed_action_still_works_and_stop_is_never_restricted(world):
    case, _, _ = begin(world)
    assert world.say(case, "tomorrow evening")  # a re-attempt, which it does allow
    case2, _, _ = begin(world)
    assert world.say(case2, "STOP") == [TEMPLATES["done_opt_out"]["en"]]


def test_a_brand_with_no_entry_behaves_as_before(world):
    _, language, templates = begin(world, language="ta", brand="Plum")
    assert language == "ta" and templates[0] == "opening"
