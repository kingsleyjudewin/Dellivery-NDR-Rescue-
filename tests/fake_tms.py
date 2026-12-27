"""A stand-in TMS for tests only, using the shapes recorded in results/TMS_FINDINGS.md."""
import copy
import json
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

EVENTS = {"reattempt": "REATTEMPT_SCHEDULED", "address": "ADDRESS_UPDATED", "payment-mode": "PAYMENT_LINK_SENT",
          "rto": "RTO_CONFIRMED", "opt-out": "CUSTOMER_OPTED_OUT"}
SERVED = {"400021", "411021", "110016", "560038", "600020", "500032", "226010", "800012", "641012", "400013"}


class Lost(Exception):
    """The request got no answer."""


class FakeTms:
    """Faults are queued and used one per call: "429", "500", "timeout" (not applied),
    "lost" (applied, no answer), "lost_then_409" (applied, no answer, and the retry gets 409)."""

    def __init__(self, ignore_keys=False, key="test-key"):
        self.ignore_keys, self.key = ignore_keys, key
        self.shipments: dict[str, dict] = {}
        self.cities: dict[str, str] = {}  # pincodes the lookup names a city for; the real TMS names none
        self.ndrs: dict[str, dict] = {}
        self.seen_keys: dict[str, tuple[int, dict]] = {}
        self.write_faults: deque[str] = deque()
        self.read_faults: deque[str] = deque()
        self.calls: list[tuple[str, str]] = []
        self.refuse_next: str | None = None

    def add(self, awb="AWB1", reason="CUSTOMER_NOT_REACHABLE", language="en", ndr_id=None, **ndr):
        record = {"ndr_id": ndr_id or f"NDR-{awb}", "awb": awb, "brand": "Plum", "reason_code": reason,
                  "courier_remark": "no answer", "attempt_no": 1, "attempted_at": datetime.now(timezone.utc).isoformat(),
                  "payment_mode": "COD", "cod_amount": 499,
                  "customer": {"name": "Test Customer", "phone": "9000000001", "preferred_language": language},
                  "address": {"line1": "1, Test Road", "city": "Mumbai", "pincode": "400013"},
                  "items": [{"sku": "S1", "name": "Kurta", "qty": 1}], "status": "open"} | ndr
        self.ndrs[awb] = record
        self.shipments[awb] = {"awb": awb, "brand": "Plum", "status": "NDR", "payment_mode": "COD", "cod_amount": 499,
                               "address": dict(record["address"]), "next_attempt": None, "payment_link": None,
                               "opted_out": False, "timeline": [{"event": "DELIVERY_FAILED"}]}
        return record

    def booked(self, awb="AWB1", event="REATTEMPT_SCHEDULED") -> int:
        return sum(entry["event"] == event for entry in self.shipments[awb]["timeline"])

    def handle(self, method, url, headers, content) -> tuple[int, dict, dict]:
        parts = urlsplit(url)
        path = [unquote(p) for p in parts.path.split("/")[2:]]
        self.calls.append((method, parts.path))
        if headers.get("authorization") != f"Bearer {self.key}":
            return 401, {"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid API key"}}, {}
        faults = self.write_faults if method == "POST" else self.read_faults
        fault = faults.popleft() if faults else None
        if fault == "429":
            return 429, {"error": {"code": "RATE_LIMITED", "message": "Too many requests"}}, {"retry-after": "2"}
        if fault == "500":
            return 500, {"error": {"code": "INTERNAL", "message": "Upstream timeout"}}, {}
        if fault == "timeout":
            raise Lost()
        answer = self._apply(method, path, parse_qs(parts.query), headers, content)
        if fault == "lost_then_409":
            self.refuse_next = "CONFLICT"
            self.seen_keys.clear()
            raise Lost()
        if fault == "lost":
            raise Lost()
        return (*answer, {})

    def _apply(self, method, path, query, headers, content) -> tuple[int, dict]:
        not_found = 404, {"error": {"code": "NOT_FOUND", "message": "No such shipment"}}
        if path == ["ndr"] and "awb" not in query:
            page, per_page = int(query.get("page", ["1"])[0]), int(query.get("per_page", ["50"])[0])
            every = [n for n in self.ndrs.values() if n["status"] == "open"]
            rows = every[(page - 1) * per_page: page * per_page]
            more = page * per_page < len(every)
            return 200, {"data": rows, "page": page, "per_page": per_page, "total": len(every), "next_page": page + 1 if more else None}
        if path == ["ndr"]:
            found = [self.ndrs[a] for a in query.get("awb", []) if a in self.ndrs]
            return 200, {"data": found, "page": 1, "per_page": 1, "total": len(found), "next_page": None}
        if path[0] == "pincodes":
            answer = {"pincode": path[1], "valid": len(path[1]) == 6, "serviceable": path[1] in SERVED}
            return 200, answer | ({"city": self.cities[path[1]]} if path[1] in self.cities else {})
        if path[0] != "shipments" or path[1] not in self.shipments:
            return not_found
        shipment = self.shipments[path[1]]
        if method == "GET":
            return 200, copy.deepcopy(shipment)
        if self.refuse_next:
            code, self.refuse_next = self.refuse_next, None
            return 409, {"error": {"code": code, "message": "conflict"}}
        key = headers.get("idempotency-key")
        if key in self.seen_keys and not self.ignore_keys:
            return self.seen_keys[key]
        answer = self._write(shipment, path[2], json.loads(content))
        if key and answer[0] == 200:
            self.seen_keys[key] = answer
        return answer

    def _write(self, shipment, action, body) -> tuple[int, dict]:
        if action == "reattempt":
            if shipment["opted_out"]:
                return 409, {"error": {"code": "OPTED_OUT", "message": "Customer opted out of messages"}}
            shipment.update(status="REATTEMPT_SCHEDULED", next_attempt={"date": body["date"], "slot": body["slot"]})
        elif action == "address":
            if body["pincode"] not in SERVED:
                return 422, {"error": {"code": "NOT_SERVICEABLE", "message": "We do not deliver to this pincode"}}
            shipment["address"] = body
        elif action == "payment-mode":
            shipment["payment_mode"] = "PREPAID_PENDING"
        elif action == "rto":
            shipment.update(status="RTO_CONFIRMED", next_attempt=None)
        else:
            shipment["opted_out"] = True
        shipment["timeline"].append({"event": EVENTS[action]})
        return 200, {k: v for k, v in copy.deepcopy(shipment).items() if k != "timeline"}

    # ---- two ways to talk to it ----

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            try:
                status, data, headers = self.handle(request.method, str(request.url), request.headers, request.content)
            except Lost:
                raise httpx.ReadTimeout("lost", request=request)
            return httpx.Response(status, json=data, headers=headers)
        return httpx.MockTransport(handler)

    def serve(self, after_apply=None) -> ThreadingHTTPServer:
        """A real HTTP server, for tests that kill the client. after_apply runs before answering a write."""
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # the writer reads the shipment before it sends
                status, data, _ = fake.handle(self.command, self.path, {k.lower(): v for k, v in self.headers.items()}, b"")
                payload = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_POST(self):
                content = self.rfile.read(int(self.headers["content-length"]))
                headers = {k.lower(): v for k, v in self.headers.items()}
                status, data, _ = fake.handle(self.command, self.path, headers, content or b"{}")
                if after_apply:
                    after_apply()
                payload = json.dumps(data).encode()
                try:
                    self.send_response(status)
                    self.send_header("content-length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError:
                    pass  # the client is gone

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=server.serve_forever, daemon=True).start()
        return server
