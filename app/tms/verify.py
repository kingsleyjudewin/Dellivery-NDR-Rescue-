"""Reads a shipment and says whether it shows our change."""

OPEN_STATUSES = ("NDR", "REATTEMPT_SCHEDULED")  # seen on the sandbox; anything else goes to the desk


def shows(action: str, body: dict, shipment: dict) -> bool:
    if action == "reattempt":
        booked = shipment.get("next_attempt") or {}
        return (booked.get("date"), booked.get("slot")) == (body["date"], body["slot"])
    if action == "address":
        address = shipment.get("address") or {}
        return all(address.get(name) == value for name, value in body.items())
    if action == "prepaid":
        return shipment.get("payment_mode") in ("PREPAID", "PREPAID_PENDING")
    if action == "rto":
        return shipment.get("status") == "RTO_CONFIRMED"
    if action == "opt_out":
        return shipment.get("opted_out") is True
    raise ValueError(action)


def allows_change(shipment: dict) -> bool:
    """The TMS would accept changes even after a return, so this check is ours."""
    return shipment.get("status") in OPEN_STATUSES and not shipment.get("opted_out")
