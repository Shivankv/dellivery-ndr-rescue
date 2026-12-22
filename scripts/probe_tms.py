"""Run this on YOUR machine (the sandbox is not reachable from every network). It calls each documented TMS
endpoint once and prints the response SHAPES (keys, not customer data), so the client can be checked/adapted.

    python scripts/probe_tms.py https://d2fx6o52qv8n2b.cloudfront.net            # creates a fresh key
    TMS_API_KEY=... python scripts/probe_tms.py https://d2fx6o52qv8n2b.cloudfront.net

Paste the output back into the chat. It never prints your API key.
"""
import json
import os
import sys
import time

import httpx

base = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("TMS_BASE_URL", "")).rstrip("/")
if not base:
    sys.exit("usage: probe_tms.py <base_url>")


def shape(x, depth=0):
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in list(x.items())[:25]} if depth < 3 else "{...}"
    if isinstance(x, list):
        return [shape(x[0], depth + 1), f"... {len(x)} items"] if x else []
    return type(x).__name__ if not isinstance(x, (bool, type(None))) else x


def show(title, r):
    print(f"\n=== {title}\n    HTTP {r.status_code}  retry-after={r.headers.get('retry-after')}")
    try:
        print("   ", json.dumps(shape(r.json()), ensure_ascii=False)[:900])
    except ValueError:
        print("   (non-JSON)", r.text[:200])


c = httpx.Client(timeout=30)
key = os.getenv("TMS_API_KEY")
if not key:
    r = c.post(f"{base}/v1/sandbox/tenants", json={"name": "ndr-probe"})
    show("POST /v1/sandbox/tenants", r)
    d = r.json()
    key = next((v for k, v in d.items() if isinstance(v, str) and ("key" in k.lower() or "token" in k.lower())), None)
    print("    (key field names:", [k for k in d], ")")
H = {"Authorization": f"Bearer {key}"}


def call(method, path, **kw):
    r = c.request(method, base + path, headers={**H, **kw.pop("headers", {})}, **kw)
    show(f"{method} {path}", r)
    time.sleep(2.2)  # stay far below 30 requests/minute
    return r


r = call("GET", "/v1/ndr", params={"status": "open", "page": 1, "per_page": 5})
items = r.json().get("items") or r.json().get("data") or (r.json() if isinstance(r.json(), list) else [])
print("    top-level keys:", list(r.json().keys()) if isinstance(r.json(), dict) else "list")
awb = items[0]["awb"] if items else None
if awb:
    call("GET", "/v1/ndr", params={"awb": awb})
    call("GET", f"/v1/shipments/{awb}")
call("GET", "/v1/pincodes/110016")
call("GET", "/v1/pincodes/11001")
call("GET", "/v1/pincodes/999999")
r = call("POST", "/v1/sandbox/ndr", json={"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en", "customer_name": "Probe User"})
new = None
try:
    d = r.json()
    new = d.get("awb") or (d.get("ndr") or {}).get("awb")
except Exception:
    pass
if new:
    from datetime import date, timedelta
    d = date.today() + timedelta(days=1)
    while d.weekday() == 6:
        d += timedelta(days=1)
    for _ in range(2):  # same Idempotency-Key twice: the second must NOT create a second booking
        call("POST", f"/v1/shipments/{new}/reattempt", headers={"Idempotency-Key": "probe-1"},
             json={"date": d.isoformat(), "slot": "evening", "note": "probe"})
    call("GET", f"/v1/shipments/{new}")
print("\nDone. Paste everything above (no secrets in it) back into the chat.")
