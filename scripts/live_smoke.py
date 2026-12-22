"""End-to-end check against the REAL sandbox, through our own eval hooks (the same path the automated tests use).

    python scripts/live_smoke.py https://d2fx6o52qv8n2b.cloudfront.net

Creates a fresh sandbox tenant and one NDR per scenario, plays the customer in English / Hinglish / Hindi / Tamil,
then reads the shipment back from the TMS to prove the write-back landed exactly once.
"""
import os
import sys
import time

import httpx
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

base = (sys.argv[1] if len(sys.argv) > 1 else os.getenv("TMS_BASE_URL", "")).rstrip("/")
http = httpx.Client(timeout=30)
key = os.getenv("TMS_API_KEY") or next(v for k, v in http.post(f"{base}/v1/sandbox/tenants", json={"name": "smoke"}).json().items()
                                       if isinstance(v, str) and ("key" in k.lower() or "token" in k.lower()))
H = {"Authorization": f"Bearer {key}"}
app = create_app(Settings(eval_hooks_enabled=True, tms_base_url=base, db_path=":memory:"))
# Enter the TestClient as a context manager so ALL requests share one event loop. Without this each request gets a
# fresh loop and the pooled HTTPS connection to the TMS dies with "Event loop is closed" (a test-harness quirk only).
_cm = TestClient(app)
c = _cm.__enter__()

SCENARIOS = [
    ("CUSTOMER_NOT_REACHABLE", "en", ["I was travelling. Deliver tomorrow in the afternoon please", "Yes, correct"]),
    ("CUSTOMER_NOT_REACHABLE", "hi", ["हाँ चाहिए, परसों शाम में आ जाइए।", "हाँ, सही है"]),
    ("ADDRESS_ISSUE", "en", ["Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102",
                             "Sorry, 411021 hai", "Haan sahi hai"]),
    ("COD_NOT_READY", "ta", ["பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?", "ஆம், சரி"]),
    ("CUSTOMER_REFUSED", "en", ["I never ordered this. Cancel it.", "Yes, correct"]),
    ("CUSTOMER_NOT_REACHABLE", "en", ["STOP"]),
]
only = {int(x) for x in sys.argv[2].split(",")} if len(sys.argv) > 2 else None   # e.g.  ... URL 6   (only scenario 6)


def get_shipment(awb, tries=6):
    """The sandbox is flaky on purpose: retry reads so a transient 5xx does not look like a failure."""
    for i in range(tries):
        d = http.get(f"{base}/v1/shipments/{awb}", headers=H).json()
        if "error" not in d:
            return d
        time.sleep(1.5 * (i + 1))
    return d


for n, (reason, lang, turns) in enumerate(SCENARIOS, 1):
    if only and n not in only:
        continue
    r = http.post(f"{base}/v1/sandbox/ndr", headers=H, json={"reason_code": reason, "language": lang, "customer_name": "Smoke Test"})
    d = r.json()
    awb = d.get("awb") or (d.get("ndr") or {}).get("awb")
    print(f"\n--- {reason} / {lang}  awb={awb}")
    s = c.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key}).json()
    print("bot:", s["messages"][0]["text"][:90])
    for t in turns:
        out = c.post(f"/api/eval/conversations/{s['conversation_id']}/messages", json={"text": t}).json()
        print("you:", t[:70], "\nbot:", " | ".join(m["text"][:80] for m in out["messages"]))
    time.sleep(1)
    print("TMS shipment:", get_shipment(awb))
    ledger = app.state.store._all("SELECT action,status,attempts FROM writes WHERE awb=?", (awb,))
    print("our write ledger:", ledger)
_cm.__exit__(None, None, None)
