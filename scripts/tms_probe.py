"""Learns the live sandbox's real behaviour and writes tms_probe_report.json (git-ignored).

Usage: uv run python scripts/tms_probe.py
Writes only to test NDRs it creates with POST /v1/sandbox/ndr.
"""
import json
import statistics
import sys
from datetime import datetime, timedelta, timezone

from tms_lib import ROOT, Sandbox, tenant_key

IST = timezone(timedelta(hours=5, minutes=30))
today = datetime.now(IST).date()


def open_day(offset: int) -> str:
    day = today + timedelta(days=offset)
    return (day + timedelta(days=1) if day.weekday() == 6 else day).isoformat()


s = Sandbox(tenant_key("TMS_API_KEY"))
findings: dict = {"run_at": datetime.now(IST).isoformat(), "today": today.isoformat()}


def make_ndr(reason="CUSTOMER_NOT_REACHABLE") -> str:
    made = s.retrying("POST", "/v1/sandbox/ndr", {"reason_code": reason, "language": "en", "customer_name": "Test Customer"}, label="create")
    return made["response"]["awb"]


def shipment(awb, label="read") -> dict:
    return s.retrying("GET", f"/v1/shipments/{awb}", label=label)["response"]


def write(awb, action, body, key=None, label="") -> list[dict]:
    """Send a write; after each 5xx or lost answer, read the shipment to see whether it was applied anyway."""
    attempts = []
    for _ in range(6):
        headers = {"Idempotency-Key": key} if key else {}
        entry = s.call("POST", f"/v1/shipments/{awb}/{action}", body, headers, label)
        attempts.append({"status": entry["status"], "response": entry["response"], "ms": entry["ms"]})
        if entry["status"] not in (None, 429) and entry["status"] < 500:
            break
        attempts[-1]["shipment_after"] = shipment(awb, f"{label}:after-failure")
    return attempts


def view(awb) -> dict:
    data = shipment(awb)
    return {k: data.get(k) for k in ("status", "payment_mode", "next_attempt", "opted_out", "address")} | {"timeline": data.get("timeline")}


def step(name, awb, action, body, key=None):
    findings[name] = {"attempts": write(awb, action, body, key, name), "shipment": view(awb)}
    last = findings[name]["attempts"][-1]
    print(f"{name}: {[a['status'] for a in findings[name]['attempts']]} {json.dumps(last['response'])[:220]}")
    print(f"    status={findings[name]['shipment']['status']} next={findings[name]['shipment']['next_attempt']} events={[e['event'] for e in findings[name]['shipment']['timeline']]}")


def main() -> None:
    # ---- re-attempt: A1, A2, and what gets refused ----
    awb = make_ndr()
    findings["fresh"] = view(awb)
    first = {"date": open_day(1), "slot": "evening", "note": "probe"}
    step("reattempt_first", awb, "reattempt", first, "probe-key-1")
    step("reattempt_same_key_same_body", awb, "reattempt", first, "probe-key-1")
    step("reattempt_same_key_other_body", awb, "reattempt", first | {"slot": "morning"}, "probe-key-1")
    step("reattempt_new_key_same_body", awb, "reattempt", first, "probe-key-2")
    step("reattempt_new_key_new_date", awb, "reattempt", {"date": open_day(3), "slot": "morning"}, "probe-key-3")
    step("reattempt_no_key", awb, "reattempt", first)
    step("reattempt_no_key_again", awb, "reattempt", first)
    refused = make_ndr()
    sunday = today + timedelta(days=(6 - today.weekday()) % 7)
    for name, body in {"sunday": {"date": sunday.isoformat(), "slot": "morning"}, "past": {"date": (today - timedelta(days=1)).isoformat(), "slot": "morning"},
                       "too_far": {"date": (today + timedelta(days=7)).isoformat(), "slot": "morning"}, "bad_slot": {"date": open_day(1), "slot": "night"},
                       "missing_slot": {"date": open_day(1)}, "bad_date": {"date": "tomorrow", "slot": "morning"},
                       "today_morning": {"date": today.isoformat(), "slot": "morning"}}.items():
        step(f"refuse_{name}", refused, "reattempt", body, f"probe-bad-{name}")

    # ---- pincodes and address: A3 ----
    pins = {}
    for pin in ("400021", "400013", "411021", "110016", "110033", "560038", "600020", "500032", "226010", "800012", "641012", "302001", "000000"):
        pins[pin] = s.retrying("GET", f"/v1/pincodes/{pin}", label="pincode")["response"]
    findings["pincodes"] = pins
    served = [p for p, r in pins.items() if r.get("serviceable")]
    unserved = [p for p, r in pins.items() if r.get("valid") and not r.get("serviceable")]
    print("served:", served, "unserved:", unserved)
    awb = make_ndr("ADDRESS_ISSUE")
    address = {"line1": "Flat 1, Probe Road", "landmark": "Probe Tank", "city": "Mumbai", "pincode": served[0]}
    step("address_unserved", awb, "address", address | {"pincode": unserved[0]}, "probe-addr-0")
    step("address_bad_pincode", awb, "address", address | {"pincode": "12345"}, "probe-addr-1")
    step("address_missing_landmark", awb, "address", {k: v for k, v in address.items() if k != "landmark"}, "probe-addr-2")
    step("address_missing_city", awb, "address", {k: v for k, v in address.items() if k != "city"}, "probe-addr-3")
    step("address_good", awb, "address", address, "probe-addr-4")
    step("address_same_key", awb, "address", address, "probe-addr-4")
    step("reattempt_after_address", awb, "reattempt", first, "probe-addr-5")

    # ---- payment, return, opt-out, and what still accepts a change (U7) ----
    awb = make_ndr("COD_NOT_READY")
    step("prepaid_bad_mode", awb, "payment-mode", {"mode": "cod"}, "probe-pay-0")
    step("prepaid", awb, "payment-mode", {"mode": "prepaid"}, "probe-pay-1")
    step("prepaid_again_new_key", awb, "payment-mode", {"mode": "prepaid"}, "probe-pay-2")
    step("reattempt_after_prepaid", awb, "reattempt", first, "probe-pay-3")
    awb = make_ndr("CUSTOMER_REFUSED")
    step("rto", awb, "rto", {"reason": "probe"}, "probe-rto-1")
    step("rto_again_new_key", awb, "rto", {"reason": "probe"}, "probe-rto-2")
    step("reattempt_after_rto", awb, "reattempt", first, "probe-rto-3")
    step("address_after_rto", awb, "address", address, "probe-rto-4")
    awb = make_ndr()
    step("opt_out", awb, "opt-out", {}, "probe-opt-1")
    step("opt_out_same_key", awb, "opt-out", {}, "probe-opt-1")
    step("opt_out_new_key", awb, "opt-out", {}, "probe-opt-2")
    step("reattempt_after_opt_out", awb, "reattempt", first, "probe-opt-3")

    # ---- error formats ----
    for name, args in {"unknown_shipment": ("GET", "/v1/shipments/NOPE"), "unknown_ndr": ("GET", "/v1/ndr?awb=NOPE"),
                       "write_unknown_shipment": ("POST", "/v1/shipments/NOPE/rto", {"reason": "x"}), "bad_status": ("GET", "/v1/ndr?status=nope")}.items():
        findings[name] = s.retrying(*args, label=name)
        print(name, findings[name]["status"], json.dumps(findings[name]["response"])[:200])
    findings["bad_key"] = s.call("GET", "/v1/ndr", headers={"Authorization": "Bearer not-a-key"}, label="bad_key", auth=False)
    print("bad_key", findings["bad_key"]["status"], findings["bad_key"]["response"])

    # ---- statuses seen (U6) ----
    rows = s.retrying("GET", "/v1/ndr?status=closed&page=1&per_page=50", label="closed")["response"]
    findings["closed_total"] = rows.get("total")
    findings["closed_statuses"] = {r["awb"]: shipment(r["awb"])["status"] for r in rows.get("data", [])[:8]}
    print("closed NDRs:", rows.get("total"), findings["closed_statuses"])

    # ---- latency, failure rate, and the shape of a 429 ----
    for _ in range(60):
        s.call("GET", f"/v1/shipments/{awb}", label="sample")
    sample = [e for e in s.log if e["label"] == "sample"]
    everything = [e for e in s.log if e["status"] != 429]
    times = sorted(e["ms"] for e in everything)
    findings["latency_ms"] = {"calls": len(times), "median": statistics.median(times), "p95": times[int(len(times) * 0.95)], "max": times[-1]}
    findings["failures"] = {"sample": f"{sum(e['status'] is None or e['status'] >= 500 for e in sample)}/{len(sample)}",
                            "all": f"{sum(e['status'] is None or e['status'] >= 500 for e in everything)}/{len(everything)}"}
    print(findings["latency_ms"], findings["failures"])
    for _ in range(40):  # deliberately exceed 30 a minute once, to see the refusal
        response = s.client.get(f"/v1/shipments/{awb}", headers=s.auth)
        if response.status_code == 429:
            findings["rate_limit"] = {"status": 429, "headers": dict(response.headers), "body": response.text[:200]}
            print("429:", response.headers.get("retry-after"), response.text[:200])
            break

    (ROOT / "tms_probe_report.json").write_text(json.dumps({"findings": findings, "calls": s.log}, indent=1, ensure_ascii=False))
    print("calls:", len(s.log), "report written")

def failed_write_experiment(writes: int = 60) -> None:
    """Does a write that answers 500 get applied anyway? Run with: tms_probe.py --failed-writes"""
    awb = make_ndr()
    ok = lost = 0
    replays = []
    for n in range(writes):
        headers = {"Idempotency-Key": f"failed-write-{awb}-{n}"}
        before = None
        entry = s.call("POST", f"/v1/shipments/{awb}/reattempt", {"date": open_day(1), "slot": "evening"}, headers, "fw")
        if entry["status"] == 200:
            ok += 1
            continue
        before = len(shipment(awb)["timeline"])
        again = s.retrying("POST", f"/v1/shipments/{awb}/reattempt", {"date": open_day(1), "slot": "evening"}, headers, "fw-replay")
        after = len(shipment(awb)["timeline"])
        replays.append({"first_status": entry["status"], "events_before_replay": before, "replay_status": again["status"],
                        "events_added_by_replay": after - before, "successes_so_far": ok})
        ok += again["status"] == 200
    events = len(shipment(awb)["timeline"]) - 1
    lost = sum(r["events_before_replay"] - 1 > r["successes_so_far"] + i for i, r in enumerate(replays))
    result = {"distinct_keys": writes, "events_on_timeline": events, "failed_first_answers": len(replays),
              "applied_despite_500": lost, "replays": replays}
    (ROOT / "tms_probe_report_writes.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result))


if __name__ == "__main__":
    failed_write_experiment() if "--failed-writes" in sys.argv else main()
