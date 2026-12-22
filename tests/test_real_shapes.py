"""Regression tests built from the response shapes observed on the live sandbox (see docs/tms_api.md)."""
import httpx

from app.tms import RateLimiter, TmsClient

EVENT = {"ndr_id": "N1", "awb": "DLVX1", "brand": "boAt", "reason_code": "CUSTOMER_NOT_REACHABLE", "courier_remark": "x",
         "attempt_no": 1, "attempted_at": "2026-12-22T01:00:00Z", "payment_mode": "COD", "cod_amount": 500,
         "customer": {"name": "A B", "phone": "9876543210", "preferred_language": "hi"},
         "address": {"line1": "1 Road", "city": "Pune", "pincode": "411001"}, "items": [{"sku": "S", "name": "n", "qty": 1}]}


def client(handler):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    async def nosleep(_): return None
    return TmsClient("http://tms", "k", http=http, limiter=RateLimiter(10_000), sleep=nosleep)


async def test_paginates_data_envelope():
    def h(req):
        page = int(req.url.params["page"])
        return httpx.Response(200, json={"data": [{**EVENT, "awb": f"A{page}"}], "page": page, "per_page": 1,
                                         "total": 3, "next_page": page + 1 if page < 3 else None})
    c = client(h)
    assert [e["awb"] async for e in c.iter_ndr(per_page=1)] == ["A1", "A2", "A3"]


async def test_get_ndr_by_awb_uses_data_envelope():
    c = client(lambda req: httpx.Response(200, json={"data": [{**EVENT, "status": "open"}], "page": 1, "per_page": 50,
                                                      "total": 1, "next_page": None}))
    assert (await c.get_ndr("DLVX1"))["awb"] == "DLVX1"


async def test_pincode_flags():
    def h(req):
        pin = req.url.path.rsplit("/", 1)[1]
        return httpx.Response(200, json={"pincode": pin, "valid": len(pin) == 6, "serviceable": pin == "110016"})
    c = client(h)
    assert await c.pincode_serviceable("110016") is True
    assert await c.pincode_serviceable("11001") is False
    assert await c.pincode_serviceable("999999") is False


async def test_write_sends_idempotency_key_and_bearer():
    seen = {}
    def h(req):
        seen.update(req.headers)
        return httpx.Response(200, json={"awb": "DLVX1", "status": "REATTEMPT_SCHEDULED", "next_attempt": {"date": "2026-12-23", "slot": "evening"}})
    c = client(h)
    r = await c.reattempt("DLVX1", "2026-12-23", "evening", "n", idem_key="abc")
    assert seen["idempotency-key"] == "abc" and seen["authorization"] == "Bearer k" and r["next_attempt"]["slot"] == "evening"
