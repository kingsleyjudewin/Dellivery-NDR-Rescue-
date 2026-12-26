"""A new address carries its own city, never the old one without saying so (audit C-3)."""
import pytest

from tests.test_service import run

ASK_CITY = "Which city is this pincode in?"


async def moved(w, address, **start):
    case, _ = await w.start(reason="ADDRESS_ISSUE", **start)
    return case, await w.say(case, address)


async def written(w):
    return (await w.rows("SELECT body->>'city' FROM tms_writes WHERE action='address'"))[0][0]


def test_a_pincode_in_another_city_is_read_back_with_that_city(empty_database):
    async def scenario(w):
        case, asked = await moved(w, "Flat 4B, MG Road, near Metro Station, 560038")  # the record says Mumbai
        assert asked == ["New address: Flat 4B, MG Road, near Metro Station, Bengaluru, 560038. Is that correct?"]
        await w.say(case, "yes")
        assert await written(w) == "Bengaluru" and w.fake.shipments["AWB1"]["address"]["city"] == "Bengaluru"

    run(empty_database, scenario)


def test_a_named_city_that_fits_the_pincode_is_used(empty_database):
    async def scenario(w):
        case, asked = await moved(w, "House 12, Station Road, near Water Tank, Bangalore, 560038")
        assert "Bengaluru, 560038" in asked[0]
        await w.say(case, "yes")
        assert await written(w) == "Bengaluru"

    run(empty_database, scenario)


def test_a_named_city_that_disagrees_with_the_pincode_is_asked_about(empty_database):
    async def scenario(w):
        case, asked = await moved(w, "House 12, Station Road, near Water Tank, Mysuru, 560038")
        assert asked == [ASK_CITY]
        assert "Mysuru, 560038" in (await w.say(case, "Mysuru"))[0]  # their answer, read back
        await w.say(case, "yes")
        assert await written(w) == "Mysuru"

    run(empty_database, scenario)


def test_a_city_given_after_the_read_back_is_checked_again(empty_database):
    async def scenario(w):
        case, _ = await moved(w, "Flat 4B, MG Road, near Metro Station, 560038")
        await w.say(case, "no")
        assert await w.say(case, "Chennai") == [ASK_CITY]
        assert not [c for c in w.fake.calls if c[0] == "POST"]

    run(empty_database, scenario)


@pytest.mark.parametrize("pincode", ["400601", "400706", "641601", "560300", "110500"])
def test_a_pincode_outside_a_city_s_own_range_is_not_guessed(empty_database, monkeypatch, pincode):
    monkeypatch.setattr("tests.fake_tms.SERVED", {"400013", pincode})

    async def scenario(w):
        _case, asked = await moved(w, f"Flat 4B, MG Road, near Metro Station, {pincode}")
        assert asked == [ASK_CITY]

    run(empty_database, scenario)


def test_the_city_the_tms_gives_wins(empty_database):
    async def scenario(w):
        w.fake.cities["560038"] = "Bangalore Urban"
        _case, asked = await moved(w, "Flat 4B, MG Road, near Metro Station, 560038")
        assert "Bangalore Urban, 560038" in asked[0]

    run(empty_database, scenario)


def test_the_same_pincode_area_keeps_the_city_and_still_reads_it_back(empty_database):
    async def scenario(w):
        _case, asked = await moved(w, "Flat 4B, MG Road, near Metro Station, 400021")
        assert "Mumbai, 400021" in asked[0]

    run(empty_database, scenario)


def test_an_unknown_pincode_area_is_asked_about(empty_database, monkeypatch):
    monkeypatch.setitem(__import__("tests.fake_tms").fake_tms.__dict__, "SERVED", {"400013", "506002"})

    async def scenario(w):
        case, asked = await moved(w, "Flat 4B, MG Road, near Metro Station, 506002")
        assert asked == [ASK_CITY]
        assert not [c for c in w.fake.calls if c[0] == "POST"]
        assert "Warangal, 506002" in (await w.say(case, "Warangal"))[0]
        await w.say(case, "yes")
        assert await written(w) == "Warangal"

    run(empty_database, scenario)
