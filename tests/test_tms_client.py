import httpx
import pytest

from app.mock_tms import create_mock_tms
from app.tms import RateLimiter, TmsClient, TmsError, TmsUnavailable
from tests.conftest import make_event


class Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def now(self):
        return self.t

    async def sleep(self, s):
        self.slept.append(s)
        self.t += s


async def make(mock_app, clock=None, **kw):
    clock = clock or Clock()
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=mock_app), base_url="http://mock")
    # Bootstrap a tenant key through the mock
    r = await http.post("http://mock/v1/sandbox/tenants", json={"name": "t"})
    key = r.json()["api_key"]
    c = TmsClient("http://mock", key, http=http, limiter=RateLimiter(28, clock.now, clock.sleep), sleep=clock.sleep, **kw)
    return c, clock


def events(n):
    return [make_event(awb=f"A{i}") for i in range(n)]


async def test_pagination_walks_all_pages():
    app = create_mock_tms(events(120), clock=lambda: 0.0, limit_per_min=10_000)
    c, _ = await make(app)
    got = [e["awb"] async for e in c.iter_ndr("open", per_page=50)]
    assert len(got) == 120 and len(set(got)) == 120


async def test_retries_on_500_for_reads():
    n = {"i": 0}

    def fail(method, path):
        if method == "GET" and path == "/v1/ndr":
            n["i"] += 1
            return "error" if n["i"] <= 3 else None

    app = create_mock_tms(events(3), force_fail=fail, limit_per_min=10_000)
    c, clock = await make(app)
    ev = await c.get_ndr("A1")
    assert ev["awb"] == "A1" and n["i"] == 4 and len(clock.slept) == 3
    assert clock.slept[1] >= clock.slept[0] * 0.9  # exponential backoff


async def test_gives_up_after_max_retries():
    app = create_mock_tms(events(1), error_rate=1.0, limit_per_min=10_000)
    c, _ = await make(app, max_retries=2)
    with pytest.raises(TmsUnavailable):
        await c.get_shipment("A0")


async def test_4xx_is_not_retried():
    app = create_mock_tms(events(1), limit_per_min=10_000)
    c, _ = await make(app)
    before = c.request_count
    with pytest.raises(TmsError) as ei:
        await c.get_shipment("NOPE")
    assert ei.value.status == 404 and c.request_count == before + 1


async def test_429_honours_retry_after_and_recovers():
    clock = Clock()
    app2 = create_mock_tms(events(2), clock=clock.now, limit_per_min=3)
    c, _ = await make(app2, clock)
    c.limiter = RateLimiter(100, clock.now, clock.sleep)  # our limiter is lax here: the server must push back
    for _ in range(6):
        await c.get_shipment("A0")                     # all succeed: the 429s were waited out, not failed
    assert any(s >= 1 for s in clock.slept)              # Retry-After was honoured


async def test_limiter_never_exceeds_28_per_minute():
    clock = Clock()
    lim = RateLimiter(28, clock.now, clock.sleep)
    stamps = []
    for _ in range(100):
        await lim.acquire()
        stamps.append(clock.t)
    for i, t in enumerate(stamps):
        assert len([x for x in stamps if t - 60 < x <= t]) <= 28


async def test_write_retried_with_same_key_after_lost_response_applies_once():
    state = {"n": 0}

    def fail(method, path):
        if method == "POST" and path.endswith("/payment-mode"):
            state["n"] += 1
            return "lost" if state["n"] <= 2 else None  # applied at the TMS, but we only see an error

    app = create_mock_tms(events(1), force_fail=fail, limit_per_min=10_000)
    c, _ = await make(app)
    resp = await c.set_prepaid("A0", idem_key="k1")
    assert resp["ok"] and state["n"] == 3
    assert app.state.hits["writes_applied"] == 1          # one booking despite three requests
    assert len(app.state.shipments["A0"]["timeline"]) == 1


async def test_write_without_idempotency_key_is_not_retried_on_5xx():
    app = create_mock_tms(events(1), error_rate=1.0, limit_per_min=10_000)
    c, _ = await make(app)
    before = c.request_count
    with pytest.raises(TmsUnavailable):
        await c.request("POST", "/v1/shipments/A0/payment-mode", json_body={"mode": "prepaid"})
    assert c.request_count == before + 1
