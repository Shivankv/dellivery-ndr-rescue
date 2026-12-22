"""In-memory TMS with the same interface as TmsClient. Used by the offline eval harness, unit tests and demo mode.

It enforces the same business rules as the real sandbox is documented to enforce (date window, no Sundays,
serviceable pincodes) and dedupes writes on Idempotency-Key, so tests can prove that we never double-book.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any, AsyncIterator

from .tms import TmsError

IST = timezone(timedelta(hours=5, minutes=30))


class FakeTms:
    def __init__(self, events: list[dict] | None = None, unserviceable: set[str] | None = None, today_fn=None):
        self.events: dict[str, dict] = {e["awb"]: e for e in (events or [])}
        self.unserviceable = unserviceable or set()
        self.today_fn = today_fn or (lambda: datetime.now(IST).date())
        self.calls: list[tuple[str, dict]] = []      # every call, for assertions
        self.writes: list[tuple[str, dict]] = []     # applied (de-duplicated) writes
        self._idem: dict[str, Any] = {}
        self.state: dict[str, dict] = {}
        self.fail_writes_first = 0                   # simulate "applied but response lost" N times
        self.opted_out: set[str] = set()

    # ---- reads --------------------------------------------------------------------------------
    async def iter_ndr(self, status: str = "open", per_page: int = 50, max_pages: int = 500) -> AsyncIterator[dict]:
        for e in list(self.events.values()):
            if e["awb"] not in self.state or not self.state[e["awb"]].get("closed"):
                yield e

    async def get_ndr(self, awb: str) -> dict | None:
        self.calls.append(("get_ndr", {"awb": awb}))
        return self.events.get(awb)

    async def get_shipment(self, awb: str) -> dict:
        return {"awb": awb, "status": "NDR", "timeline": [w for w in self.writes if w[1].get("awb") == awb]}

    async def pincode_serviceable(self, pincode: str) -> bool:
        self.calls.append(("pincode", {"pincode": pincode}))
        return len(pincode) == 6 and pincode.isdigit() and pincode not in self.unserviceable and not pincode.startswith("0")

    # ---- writes -------------------------------------------------------------------------------
    def _apply(self, name: str, awb: str, body: dict, idem_key: str) -> Any:
        self.calls.append((name, {"awb": awb, **body, "idem": idem_key}))
        if idem_key in self._idem:
            return self._idem[idem_key]
        if awb not in self.events:
            raise TmsError(404, {"error": "unknown awb"})
        resp = {"ok": True, "awb": awb, "action": name}
        if name == "payment-mode":
            resp["payment_link"] = f"https://pay.example/{awb}"
        self._idem[idem_key] = resp
        self.writes.append((name, {"awb": awb, **body}))
        self.state.setdefault(awb, {})[name] = body
        return resp

    async def reattempt(self, awb: str, date_s: str, slot: str, note: str, idem_key: str) -> Any:
        d = date.fromisoformat(date_s)
        today = self.today_fn()
        if d < today or d > today + timedelta(days=3) or d.weekday() == 6 or slot not in ("morning", "afternoon", "evening"):
            self.calls.append(("reattempt_rejected", {"awb": awb, "date": date_s, "slot": slot}))
            raise TmsError(422, {"error": "invalid re-attempt window"})
        return self._apply("reattempt", awb, {"date": date_s, "slot": slot, "note": note}, idem_key)

    async def update_address(self, awb: str, line1: str, landmark: str, city: str, pincode: str, idem_key: str) -> Any:
        if not await self.pincode_serviceable(pincode):
            self.calls.append(("address_rejected", {"awb": awb, "pincode": pincode}))
            raise TmsError(422, {"error": "pincode not serviceable"})
        return self._apply("address", awb, {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}, idem_key)

    async def set_prepaid(self, awb: str, idem_key: str) -> Any:
        return self._apply("payment-mode", awb, {"mode": "prepaid"}, idem_key)

    async def rto(self, awb: str, reason: str, idem_key: str) -> Any:
        return self._apply("rto", awb, {"reason": reason}, idem_key)

    async def opt_out(self, awb: str, idem_key: str) -> Any:
        self.opted_out.add(awb)
        return self._apply("opt-out", awb, {}, idem_key)

    # ---- test helpers -------------------------------------------------------------------------
    def writes_for(self, awb: str, name: str | None = None) -> list[dict]:
        return [b for n, b in self.writes if b.get("awb") == awb and (name is None or n == name)]


def load_events(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
