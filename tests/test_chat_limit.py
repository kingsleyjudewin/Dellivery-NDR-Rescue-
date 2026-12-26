"""The chat page takes 20 customer messages for an order in 10 minutes. The evaluation endpoints do not."""
import pytest

from tests.desk_world import desk_world


@pytest.fixture
def world(empty_database, monkeypatch):
    with desk_world(empty_database, monkeypatch) as w:
        yield w


def chat(world, case) -> str:
    world.login()
    return "/api/chat/" + world.client.get(f"/api/desk/cases/{case}").json()["chat_path"].removeprefix("/c/")


def send(world, url, text="hello", number=0):
    return world.client.post(url, json={"text": text, "client_id": f"{text}-{number}"})


def use_up(world, url):
    for number in range(20):
        assert send(world, url, number=number).status_code == 200


def customer_messages(world) -> int:
    return world.rows("SELECT count(*) FROM messages WHERE sender='customer'")[0][0]


def test_the_twenty_first_message_is_refused_with_a_clear_reason(world):
    url = chat(world, world.start())
    use_up(world, url)
    refused = send(world, url, number=20)
    assert refused.status_code == 429
    assert refused.json()["error"]["message"].startswith("Too many messages. Please wait a few minutes")
    assert customer_messages(world) == 20  # the refused one is not saved or read
    assert world.client.get(url).status_code == 200  # the page still shows the conversation


def test_another_order_has_its_own_count(world):
    first, second = chat(world, world.start()), chat(world, world.start())
    use_up(world, first)
    assert send(world, second).status_code == 200


def test_messages_are_taken_again_after_ten_minutes(world):
    url = chat(world, world.start())
    use_up(world, url)
    limiter = world.client.app.state.chat_messages
    now = limiter.clock()
    limiter.clock = lambda: now + 601
    assert send(world, url, number=20).status_code == 200


def test_stop_is_never_refused(world):
    url = chat(world, world.start())
    use_up(world, url)
    assert send(world, url, "STOP").status_code == 200
    assert world.rows("SELECT count(*) FROM opt_outs")[0][0] >= 1


def test_the_evaluation_endpoints_are_not_limited_and_use_none_of_the_count(world):
    case = world.start()
    for number in range(30):
        world.say(case, f"hello {number}")  # asserts 200
    url = chat(world, case)
    use_up(world, url)
    assert send(world, url, number=20).status_code == 429
    world.say(case, "still answered")
