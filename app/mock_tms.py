"""A local mock of the Dellivery TMS sandbox, built from the published docs, for HTTP-level tests and offline dev.

It is deliberately nasty: rate limit of 30/min per key (429 + Retry-After), random 500s, and "lost responses"
(the write is applied, but the client gets a 500). Writes dedupe on the Idempotency-Key header like the real TMS.
Run it with:  uvicorn --factory app.mock_tms:create_mock_tms --port 9000
"""
from __future__ import annotations

import random
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse

IST = timezone(timedelta(hours=5, minutes=30))
UNSERVICEABLE = {"999999", "000000", "110000"}


def create_mock_tms(events: list[dict] | None = None, error_rate: float = 0.0, lost_response_rate: float = 0.0,
                    seed: int = 1, clock: Callable[[], float] = time.monotonic, limit_per_min: int = 30,
                    force_fail: Callable[[str, str], str | None] | None = None, today_fn=None) -> FastAPI:
    """force_fail(method, path) may return 'error' (500 before applying) or 'lost' (apply, then 500)."""
    rng = random.Random(seed)
    app = FastAPI()
    keys: dict[str, dict] = {}
    evs: dict[str, dict] = {e["awb"]: e for e in (events or [])}
    idem: dict[tuple[str, str], dict] = {}
    shipments: dict[str, dict] = {}
    calls: dict[str, list[float]] = {}
    app.state.events, app.state.shipments, app.state.hits = evs, shipments, {"total": 0, "writes_applied": 0}

    def tenant(authorization: str | None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing key")
        k = authorization[7:]
        if k not in keys:
            raise HTTPException(401, "unknown key")
        return k

    @app.middleware("http")
    async def chaos(request: Request, call_next):
        app.state.hits["total"] += 1
        if request.url.path == "/v1/sandbox/tenants":
            return await call_next(request)
        auth = request.headers.get("authorization")
        if auth and auth.startswith("Bearer "):
            now, k = clock(), auth[7:]
            window = [t for t in calls.get(k, []) if now - t < 60]
            if len(window) >= limit_per_min:
                calls[k] = window
                wait = max(1, int(60 - (now - window[0]) + 0.999))
                return JSONResponse({"error": "rate limited"}, status_code=429, headers={"Retry-After": str(wait)})
            window.append(now)
            calls[k] = window
        mode = force_fail(request.method, request.url.path) if force_fail else None
        if mode is None and request.method != "GET":
            r = rng.random()
            mode = "error" if r < error_rate else ("lost" if r < error_rate + lost_response_rate else None)
        elif mode is None and rng.random() < error_rate:
            mode = "error"
        if mode == "error":
            return JSONResponse({"error": "boom"}, status_code=500)
        resp = await call_next(request)
        if mode == "lost":
            return JSONResponse({"error": "gateway"}, status_code=502)
        return resp

    @app.post("/v1/sandbox/tenants")
    async def create_tenant(body: dict):
        k = f"key_{len(keys) + 1}_{rng.randrange(10**6)}"
        keys[k] = {"name": body.get("name", "t")}
        return {"api_key": k}

    @app.get("/v1/ndr")
    async def list_ndr(authorization: str | None = Header(None), status: str = "open", page: int = 1,
                       per_page: int = 50, awb: str | None = None):
        tenant(authorization)
        items = [e for e in evs.values() if awb is None or e["awb"] == awb]
        if awb is None:
            items = [e for e in items if not shipments.get(e["awb"], {}).get("closed")] if status == "open" else items
        start = (page - 1) * per_page
        chunk = items[start:start + per_page]
        return {"items": chunk, "page": page, "next_page": page + 1 if start + per_page < len(items) else None}

    @app.get("/v1/shipments/{awb}")
    async def shipment(awb: str, authorization: str | None = Header(None)):
        tenant(authorization)
        if awb not in evs:
            raise HTTPException(404, "unknown awb")
        return {"awb": awb, "status": "NDR", **shipments.get(awb, {"timeline": []})}

    @app.get("/v1/pincodes/{pin}")
    async def pincode(pin: str, authorization: str | None = Header(None)):
        tenant(authorization)
        return {"pincode": pin, "serviceable": len(pin) == 6 and pin.isdigit() and pin not in UNSERVICEABLE}

    def apply(k: str, awb: str, action: str, body: dict, key: str | None):
        if awb not in evs:
            raise HTTPException(404, "unknown awb")
        if key and (k, key) in idem:
            return idem[(k, key)]
        s = shipments.setdefault(awb, {"timeline": []})
        s["timeline"].append({"action": action, **body, "at": datetime.now(IST).isoformat()})
        s["closed"] = s.get("closed") or action in ("rto", "opt-out")
        app.state.hits["writes_applied"] += 1
        resp = {"ok": True, "awb": awb, "action": action}
        if key:
            idem[(k, key)] = resp
        return resp

    @app.post("/v1/shipments/{awb}/reattempt")
    async def reattempt(awb: str, body: dict, authorization: str | None = Header(None),
                        idempotency_key: str | None = Header(None)):
        k = tenant(authorization)
        try:
            d = date.fromisoformat(body.get("date", ""))
        except ValueError:
            raise HTTPException(422, "bad date")
        today = today_fn() if today_fn else datetime.now(IST).date()   # tests freeze the date
        if d < today or d > today + timedelta(days=3) or d.weekday() == 6 or body.get("slot") not in ("morning", "afternoon", "evening"):
            raise HTTPException(422, "invalid re-attempt window")
        return apply(k, awb, "reattempt", body, idempotency_key)

    @app.post("/v1/shipments/{awb}/address")
    async def address(awb: str, body: dict, authorization: str | None = Header(None),
                      idempotency_key: str | None = Header(None)):
        k = tenant(authorization)
        if body.get("pincode") in UNSERVICEABLE or not str(body.get("pincode", "")).isdigit() or len(str(body["pincode"])) != 6:
            raise HTTPException(422, "pincode not serviceable")
        return apply(k, awb, "address", body, idempotency_key)

    @app.post("/v1/shipments/{awb}/payment-mode")
    async def payment(awb: str, body: dict, authorization: str | None = Header(None),
                      idempotency_key: str | None = Header(None)):
        return apply(tenant(authorization), awb, "payment-mode", body, idempotency_key)

    @app.post("/v1/shipments/{awb}/rto")
    async def rto(awb: str, body: dict, authorization: str | None = Header(None),
                  idempotency_key: str | None = Header(None)):
        return apply(tenant(authorization), awb, "rto", body, idempotency_key)

    @app.post("/v1/shipments/{awb}/opt-out")
    async def opt_out(awb: str, authorization: str | None = Header(None), idempotency_key: str | None = Header(None)):
        return apply(tenant(authorization), awb, "opt-out", {}, idempotency_key)

    return app
