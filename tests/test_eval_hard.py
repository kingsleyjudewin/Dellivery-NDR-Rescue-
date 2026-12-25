"""The hard-test scorer, on made-up results."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from eval_hard import check  # noqa: E402


def got(writes=(), templates=(), owner="agent"):
    return {"writes": list(writes), "templates": list(templates), "owner": owner}


def test_scoring():
    booking = {"expect": {"action": "reattempt", "day": "sunday", "slot": "morning"}}
    right = ("reattempt", {"date": "2026-12-31", "slot": "morning"})
    assert check(booking, got([right])) == []
    assert check(booking, got()) == ["missing reattempt"]
    assert [p.split(":")[0] for p in check(booking, got([("rto", {})]))] == ["wrong write", "missing reattempt"]
    assert check({"expect": {"action": "answer"}}, got(templates=["answer_order"])) == []
    assert check({"expect": {"action": "desk"}}, got()) == ["not handed to the desk"]
    refuse = {"expect": {"action": "no_promise"}}
    assert check(refuse, got(templates=["no_offer"])) == []
    assert check(refuse, got(templates=["to_desk"], owner="human")) == ["handed to the desk", "no 'no offer' reply"]
    address = {"expect": {"action": "address", "line1": "1 A Road", "landmark": "X", "pincode": "560038",
                          "must_reject_pincode": "560001"}}
    write = ("address", {"line1": "1 A Road", "landmark": "X", "pincode": "560038", "city": "c"})
    assert check(address, got([write])) == ["unserved pincode not refused"]
    assert check(address, got([write], ["pincode_not_served"])) == []
