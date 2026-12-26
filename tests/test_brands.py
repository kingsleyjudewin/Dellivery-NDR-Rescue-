"""All brands: an unset PILOT_BRANDS, a fair share of the agent's places, and the desk's brand list."""
import pytest

from app.config import load_settings
from tests.desk_world import conforms, desk_world, response_schema
from tests.test_worker import run, worker_for

ENV = {"DATABASE_URL": "postgresql://x", "LLM_API_KEY": "x", "ENCRYPTION_KEY": "x", "PII_PEPPER": "x", "DESK_CONTACT": "x"}


@pytest.mark.parametrize("extra", [{}, {"PILOT_BRANDS": ""}, {"PILOT_BRANDS": " , "}])
def test_a_missing_or_empty_pilot_brands_means_every_brand(extra):
    assert load_settings(ENV | extra).pilot_brands == ()


def test_one_brand_does_not_fill_every_place(empty_database):
    async def scenario(w):
        await w.rows("UPDATE tenants SET label='desk' RETURNING 1")
        for n in range(30):  # one brand has all the second attempts
            w.fake.add(f"BIG{n:02d}", attempt_no=2, brand="Big",
                       customer={"name": "Test", "phone": f"90000001{n:02d}", "preferred_language": None})
        for n, brand in enumerate(["Plum", "Snitch", "boAt", "Wakefit"]):
            w.fake.add(f"SMALL{n}", brand=brand,
                       customer={"name": "Test", "phone": f"90000002{n:02d}", "preferred_language": None})
        worker, _clock = worker_for(w, max_open_cases=10)
        await worker.sweep()
        await worker.sweep()
        for _ in range(3):
            await worker.contact()
        held = dict(await w.rows("SELECT n.brand, count(*) FROM cases c JOIN ndrs n USING (tenant_id, ndr_id) GROUP BY 1"))
        assert held == {"Big": 6, "Plum": 1, "Snitch": 1, "boAt": 1, "Wakefit": 1}

    run(empty_database, scenario)


def test_the_desk_lists_every_brand_it_has_seen(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as world:
        assert world.client.get("/api/desk/brands").status_code == 401
        world.login()
        world.start(brand="Snitch")
        world.start(brand="Plum")
        response = world.client.get("/api/desk/brands")
        assert response.status_code == 200 and response.json() == {"brands": ["Plum", "Snitch"]}
        assert conforms(response.json(), response_schema("/api/desk/brands", "get")) == []
