import pytest

from app.agent.address import parse_address
from tests.gold import gold_rows


def test_all_55_gold_address_conversations():
    rows = [r for r in gold_rows() if r["gold"]["action"] == "address_update"]
    assert len(rows) == 55
    wrong = []
    for row in rows:
        *messages, _yes = row["customer_turns"]
        parts = [parse_address(m) for m in messages]
        merged = {f: next((v for p in reversed(parts) if (v := getattr(p, f))), None) for f in ("line1", "landmark", "pincode")}
        want = {f: row["gold"][f] for f in merged}
        if row["gold"]["must_reject_pincode"]:  # first message: keep the rest, ask only for the pincode
            if parts[0].missing != ("pincode",) or not parts[0].bad_pincode or parts[1].missing != ("line1", "landmark"):
                wrong.append((row["conversation_id"], "bad pincode handling", parts))
        if merged != want:
            wrong.append((row["conversation_id"], merged, want))
    assert not wrong, wrong


# Messier messages, written for this project: (text, line1, landmark, pincode)
MESSY = {
    "no commas": ("flat 302 shanti apartments sector 21 near sbi atm 560038", "flat 302 shanti apartments sector 21", "sbi atm", "560038"),
    "pincode first": ("560038, Flat 302, Shanti Apartments, near SBI ATM", "Flat 302, Shanti Apartments", "SBI ATM", "560038"),
    "landmark first": ("near Hanuman temple, House 14, 2nd Cross, Kamaraj Nagar, 411021", "House 14, 2nd Cross, Kamaraj Nagar", "Hanuman temple", "411021"),
    "landmark first, no commas": ("near hanuman temple house 14 2nd cross kamaraj nagar 411021", "house 14 2nd cross kamaraj nagar", "hanuman temple", "411021"),
    "typos in labels": ("Flatt 302, Shanti Apartmnts, Sector21, lanmark SBI ATM, pincod 560038", "Flatt 302, Shanti Apartmnts, Sector21", "SBI ATM", "560038"),
    "short forms": ("H.No. 5, Gandhi Nagar, nr. City Park, pin: 110016", "H.No. 5, Gandhi Nagar", "City Park", "110016"),
    "missing landmark": ("12 MG Road, 560001", "12 MG Road", None, "560001"),
    "missing pincode": ("Plot 9, Lane 4, near City Mall", "Plot 9, Lane 4", "City Mall", None),
    "only pincode": ("pincode is 400021", None, None, "400021"),
    "only landmark": ("near the big temple", None, "the big temple", None),
    "spaced pincode, opposite": ("23/4 Nehru Street, opposite bus stand, 600 020", "23/4 Nehru Street", "opposite bus stand", "600020"),
    "hindi digits": ("मकान १२, गांधी नगर, मंदिर के पास, पिनकोड ११००१६", "मकान 12, गांधी नगर", "मंदिर", "110016"),
    "tamil digits": ("12, காந்தி தெரு, பள்ளி அருகில், பின்கோடு ௬௦௦௦௨௦", "12, காந்தி தெரு", "பள்ளி", "600020"),
    "hinglish, no commas": ("mera address flat 5 shanti nagar sbi bank ke paas pin 226010", "flat 5 shanti nagar", "sbi bank", "226010"),
    "new lines": ("Flat 7\nLake View Society\nnear D Mart\n411045", "Flat 7, Lake View Society", "D Mart", "411045"),
    "phone number included": ("Flat 3, MG Road, near park, 560001, call 9000000001", "Flat 3, MG Road", "park", "560001"),
    "labels with colons": ("Address: 45 Lake Road; Landmark: water tank; Pin: 500032", "45 Lake Road", "water tank", "500032"),
    "complaint only": ("the address is wrong", None, None, None),
    "confirmation is not an address": ("Yes, correct", None, None, None),
    "time is not an address": ("kal 5 baje aana", None, None, None),
}


@pytest.mark.parametrize("name", MESSY)
def test_messy_message(name):
    text, line1, landmark, pincode = MESSY[name]
    got = parse_address(text)
    assert (got.line1, got.landmark, got.pincode) == (line1, landmark, pincode)


@pytest.mark.parametrize("pincode", ["41102", "4110211", "011001"])
def test_invalid_pincode_keeps_the_other_fields_and_asks_only_for_it(pincode):
    got = parse_address(f"Flat 1, MG Road, near park, pincode {pincode}")
    assert (got.line1, got.landmark, got.pincode) == ("Flat 1, MG Road", "park", None)
    assert got.missing == ("pincode",) and got.bad_pincode


@pytest.mark.parametrize("lead", ["New address:", "नया पता:", "naya pata:", "புதிய முகவரி", "puthiya mugavari:"])
def test_a_new_address_lead_in_is_not_part_of_the_house_line(lead):
    assert parse_address(f"{lead} B-9, Anna Nagar, 600020").line1 == "B-9, Anna Nagar"

