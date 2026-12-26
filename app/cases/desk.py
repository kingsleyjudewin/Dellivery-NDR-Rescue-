"""What an operator can do. Same service, store and writer as the agent; no SQL here."""
import time
from dataclasses import dataclass
from datetime import date

from psycopg import errors

from app.agent.dates import fit_date
from app.cases import store
from app.cases.service import Service
from app.tms import verify
from app.tms.client import TmsError
from app.tms.verify import returned
from app.tms.writer import GUARDED, ReturnHeld, Unsettled

WRITE_SECONDS = 20
BEING_RETURNED = "This order is being returned. No booking, address or payment change can be made."
SHIPMENT_CACHE_SECONDS = 60


class Refused(Exception):
    """Shown to the operator as it is."""


@dataclass
class Desk:
    service: Service
    tenant: str

    def __post_init__(self):
        self.pool = self.service.pool
        self._shipments: dict[str, tuple[float, dict]] = {}

    async def row(self, case_id) -> dict | None:
        """Only this desk's cases. None for anything else."""
        case = await store.newest(self.pool, case_id)
        if case is None or case["tenant_id"] != self.tenant:
            return None
        return await store.desk_row(self.pool, self.tenant, case["id"])

    async def take_over(self, row: dict, operator: str) -> None:
        if row["operator"] != operator and not await store.take_over(self.pool, row["id"], operator):
            now = await store.desk_row(self.pool, self.tenant, row["id"])
            if now["operator"] == operator:
                return
            raise Refused(f"{now['operator']} is handling this case." if now["operator"] else "This case is closed.")

    def _must_own(self, row: dict, operator: str) -> None:
        if row["operator"] != operator:
            raise Refused(f"{row['operator']} is handling this case." if row["operator"] else "Take over the case first.")

    async def reply(self, row: dict, operator: str, text: str) -> dict:
        self._must_own(row, operator)
        message = await store.operator_message(self.pool, row["id"], operator, text)
        if message is None:
            raise Refused("Customer opted out. Messages are blocked.")
        return message

    async def hand_back(self, row: dict, operator: str) -> None:
        self._must_own(row, operator)
        if not await store.hand_back(self.pool, row["id"], operator):
            raise Refused("This case cannot be handed back.")

    async def close(self, row: dict, operator: str, note: str) -> None:
        self._must_own(row, operator)
        if not await store.desk_close(self.pool, row["id"], operator, note):
            raise Refused("This case is already closed.")

    async def check(self, row: dict, operator: str, write_id) -> dict:
        """Look again for a write under review. Found: it is confirmed. Not found: nothing changes."""
        write, shipment = await self._under_review(row, operator, write_id)
        if verify.shows(write["action"], write["body"], shipment):
            await store.settle_review(self.pool, write["id"], operator)
        return await store.write_row(self.pool, write["id"])

    async def release(self, row: dict, operator: str, write_id, reason: str) -> dict:
        """Only an operator releases, and only on a fresh read that does not show the change."""
        write, shipment = await self._under_review(row, operator, write_id)
        if write["action"] == "opt_out":
            raise Refused("A request to stop messages cannot be released.")
        if verify.shows(write["action"], write["body"], shipment):
            await store.settle_review(self.pool, write["id"], operator)
            raise Refused("The TMS shows this change. It is now marked as confirmed, not released.")
        await store.settle_review(self.pool, write["id"], operator, reason=reason,
                                  booked=shipment.get("next_attempt"))
        return await store.write_row(self.pool, write["id"])

    async def _under_review(self, row: dict, operator: str, write_id) -> tuple[dict, dict]:
        """The write and a fresh read of its shipment, never the cached one."""
        if row["operator"] not in (None, operator):
            self._must_own(row, operator)
        writes, _ = await store.history(self.pool, row["id"])
        write = next((w for w in writes if str(w["id"]) == str(write_id) and w["status"] == "manual_review"), None)
        if write is None:
            raise Refused("Only a change that needs review can be checked.")
        try:
            tms = await self.service.tms_for(self.tenant)
            shipment = await tms.get_shipment(row["awb"], time.monotonic() + WRITE_SECONDS)
        except TmsError:
            shipment = None
        if shipment is None:
            raise Refused("The shipment could not be checked. Try again.")
        self._shipments.pop(row["awb"], None)
        return write, shipment

    async def act(self, row: dict, operator: str, action: str, values: dict) -> dict:
        """A TMS change by the operator, with the same checks and write protocol as the agent's."""
        self._must_own(row, operator)
        case = await store.newest(self.pool, row["id"])
        deadline = time.monotonic() + WRITE_SECONDS
        tms = await self.service.tms_for(self.tenant)
        if action == "opt_out":
            await self.service.opt_out(case, None, deadline)
            writes, _ = await store.history(self.pool, row["id"])
            sent = [w for w in writes if w["action"] == "opt_out"]
            if not sent:
                raise Refused("The customer had already opted out.")
            return sent[-1]
        if action in GUARDED:
            try:
                shipment = await tms.get_shipment(case["awb"], deadline)
            except TmsError:
                raise Refused("The shipment could not be checked. Try again.") from None
            if returned(shipment):
                raise Refused(BEING_RETURNED)
        body = await self._checked_body(case, action, values, tms, deadline)
        try:
            write_id = await store.operator_write(self.pool, row["id"], operator, action, body)
        except ReturnHeld:
            raise Refused(BEING_RETURNED) from None
        except (errors.UniqueViolation, Unsettled):
            writes, _ = await store.history(self.pool, row["id"])
            if any(w["status"] == "manual_review" for w in writes):
                raise Refused("An earlier change needs review. Use Check TMS again, or release it.") from None
            raise Refused("An earlier booking is still unsettled. Wait for it to finish.") from None
        if write_id is None:
            raise Refused("Not allowed now: the case is closed or the customer opted out.")
        await self.service.writer.run(tms, write_id, deadline)
        self._shipments.pop(case["awb"], None)
        return await store.write_row(self.pool, write_id)

    async def _checked_body(self, case, action, values, tms, deadline) -> dict:
        if action == "reattempt":
            day, slot = values.get("date"), values.get("slot")
            if not day or not slot or fit_date(date.fromisoformat(day), slot, self.service.now()).reason != "ok":
                raise Refused("Pick a date from today to 3 days ahead, not a Sunday, and a slot that has not started.")
            return {"date": day, "slot": slot}
        if action == "address":
            parts = {name: (values.get(name) or "").strip() for name in ("line1", "landmark", "city", "pincode")}
            if not all(parts.values()):
                raise Refused("Give the house line, landmark, city and pincode.")
            try:
                served = await tms.get_pincode(parts["pincode"], deadline)
            except TmsError:
                raise Refused("The pincode could not be checked. Try again.") from None
            if not served:
                raise Refused("The TMS does not deliver to this pincode.")
            return parts
        return {"mode": "prepaid"} if action == "prepaid" else {"reason": "customer request"}

    async def shipment(self, awb: str) -> dict:
        """Read from the TMS, kept for a minute: the case page polls every 3 seconds."""
        cached = self._shipments.get(awb)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        try:
            tms = await self.service.background(self.tenant)
            data = await tms.get_shipment(awb, time.monotonic() + 3)
        except TmsError:
            return (cached[1] | {"stale": True}) if cached else {"error": "The TMS did not answer."}
        found = {k: v for k, v in (data or {}).items() if k != "timeline"} | {"read_at": self.service.now().isoformat()}
        self._shipments[awb] = (time.monotonic() + SHIPMENT_CACHE_SECONDS, found)
        return found
