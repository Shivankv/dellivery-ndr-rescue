import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.agent import Agent  # noqa: E402
from app.brands import BrandConfigs  # noqa: E402
from app.config import Settings  # noqa: E402
from app.fake_tms import FakeTms  # noqa: E402
from app.service import Service  # noqa: E402
from app.store import Store  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
BASE_NOW = datetime(2026, 12, 21, 8, 0, tzinfo=IST)   # a Monday


def make_event(awb="AWB1", reason="CUSTOMER_NOT_REACHABLE", lang=None, phone="9876543210", brand="boAt", city="Pune"):
    return {"ndr_id": f"N-{awb}", "awb": awb, "brand": brand, "reason_code": reason, "attempt_no": 1,
            "payment_mode": "COD", "cod_amount": 899,
            "customer": {"name": "Asha Rao", "phone": phone, "preferred_language": lang},
            "address": {"line1": "1 Old Road", "city": city, "pincode": "411001"}, "items": []}


@pytest.fixture
def env():
    clock = {"t": BASE_NOW.timestamp()}
    tms = FakeTms(today_fn=lambda: BASE_NOW.date())
    svc = Service(Store(":memory:"), Settings(), lambda key: tms, Agent(), BrandConfigs(),
                  now_fn=lambda: BASE_NOW, clock=lambda: clock["t"])

    async def start(**kw):
        ev = make_event(**kw)
        tms.events[ev["awb"]] = ev
        cid, opening = await svc.start_from_event(ev, reuse=False)
        return cid, opening

    class E:
        pass

    e = E()
    e.tms, e.svc, e.clock, e.start = tms, svc, clock, start
    return e
