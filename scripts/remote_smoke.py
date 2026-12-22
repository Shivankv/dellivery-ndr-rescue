"""End-to-end check of a DEPLOYED app, over plain HTTP, exactly like the automated tests: seed an NDR in the TMS sandbox,
call the deployed app's /api/eval/... hooks, then read the shipment back from the TMS.

    python scripts/remote_smoke.py https://your-app.onrender.com
    python scripts/remote_smoke.py https://your-app.onrender.com 4,6        # only scenarios 4 and 6
    TMS_BASE_URL=... python scripts/remote_smoke.py https://your-app.onrender.com

(scripts/live_smoke.py is different: it starts our app in-process and takes the TMS URL as its argument.)
"""
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import httpx

app_url = (sys.argv[1] if len(sys.argv) > 1 else "").rstrip("/")
if not app_url.startswith("http"):
    sys.exit("usage: python scripts/remote_smoke.py https://your-deployed-app [scenario numbers, e.g. 1,4]")
tms = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
only = {int(x) for x in sys.argv[2].split(",")} if len(sys.argv) > 2 else None
http = httpx.Client(timeout=httpx.Timeout(120.0, connect=30.0))   # generous: a sleeping free instance needs ~1 min to wake

key = os.getenv("TMS_API_KEY") or next(v for k, v in http.post(f"{tms}/v1/sandbox/tenants", json={"name": "remote-smoke"}).json().items()
                                       if isinstance(v, str) and ("key" in k.lower() or "token" in k.lower()))
H = {"Authorization": f"Bearer {key}"}

SCENARIOS = [
    ("CUSTOMER_NOT_REACHABLE", "en", ["I was travelling. Deliver tomorrow in the afternoon please", "Yes, correct"]),
    ("CUSTOMER_NOT_REACHABLE", "hi", ["हाँ चाहिए, परसों शाम में आ जाइए।", "हाँ, सही है"]),
    ("ADDRESS_ISSUE", "en", ["Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102",
                             "Sorry, 411021 hai", "Haan sahi hai"]),
    ("COD_NOT_READY", "ta", ["பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?", "ஆம், சரி"]),
    ("CUSTOMER_REFUSED", "en", ["I never ordered this. Cancel it.", "Yes, correct"]),
    # 6: the customer changes their mind AFTER the "Done!" message; expect the TMS to end on the NEW date (see CHANGE_TO below)
    ("CUSTOMER_NOT_REACHABLE", "en", ["Tomorrow afternoon please", "Yes", "__CHANGE__", "Yes"]),
    # 7: STOP last: it opts the (shared) test phone out for this tenant, so nothing after it would get a message
    ("CUSTOMER_NOT_REACHABLE", "en", ["STOP"]),
]
_ist = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
CHANGE_TO = next(_ist + timedelta(days=d) for d in (2, 3, 1) if (_ist + timedelta(days=d)).weekday() != 6)
SCENARIOS[5][2][2] = f"Actually can you make it {CHANGE_TO.day} {CHANGE_TO.strftime('%b')} evening?"


def get_shipment(awb, tries=6):
    for i in range(tries):
        d = http.get(f"{tms}/v1/shipments/{awb}", headers=H).json()
        if "error" not in d:
            return d
        time.sleep(1.5 * (i + 1))
    return d


def post_app(path, body):
    r = http.post(f"{app_url}{path}", json=body)
    if r.status_code != 200:
        sys.exit(f"\nFAILED: POST {path} -> HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


print("health:", http.get(f"{app_url}/healthz").text)
for n, (reason, lang, turns) in enumerate(SCENARIOS, 1):
    if only and n not in only:
        continue
    d = http.post(f"{tms}/v1/sandbox/ndr", headers=H, json={"reason_code": reason, "language": lang, "customer_name": "Smoke Test"}).json()
    awb = d.get("awb") or (d.get("ndr") or {}).get("awb")
    print(f"\n--- {n}: {reason} / {lang}  awb={awb}")
    s = post_app("/api/eval/conversations", {"awb": awb, "tms_api_key": key})
    if not s["messages"]:
        print("bot: (no message: the app treats this phone number as opted out, e.g. after the STOP scenario)")
        continue
    print("bot:", s["messages"][0]["text"][:90])
    for t in turns:
        out = post_app(f"/api/eval/conversations/{s['conversation_id']}/messages", {"text": t})
        print("you:", t[:70], "\nbot:", " | ".join(m["text"][:80] for m in out["messages"]))
    time.sleep(1)
    sh = get_shipment(awb)
    print("TMS:", {k: sh.get(k) for k in ("status", "payment_mode", "next_attempt", "opted_out")}, "| address:", sh.get("address"))
    print("timeline:", [e.get("event") for e in sh.get("timeline", [])])
    if n == 6:
        ok = (sh.get("next_attempt") or {}).get("date") == CHANGE_TO.isoformat()
        print("CHANGE OF MIND:", "PASS" if ok else f"CHECK: expected next_attempt {CHANGE_TO.isoformat()} evening")
