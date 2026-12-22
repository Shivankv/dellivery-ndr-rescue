"""Play the customer yourself against the DEPLOYED app, through the same hooks the automated graders use.

    python scripts/grader_sim.py https://your-app.onrender.com                      # asks what to simulate, then you type messages
    python scripts/grader_sim.py https://your-app.onrender.com -r ADDRESS_ISSUE -l hinglish
    python scripts/grader_sim.py https://your-app.onrender.com -r CUSTOMER_NOT_REACHABLE -l ta -s "நாளை காலை" -s "ஆம்"
    python scripts/grader_sim.py https://your-app.onrender.com -f my_messages.txt   # one customer message per line

While chatting: /tms shows what the TMS holds right now, /quit ends (and prints the final TMS state).
Reasons: CUSTOMER_NOT_REACHABLE, ADDRESS_ISSUE, COD_NOT_READY, CUSTOMER_REFUSED.  Languages: en, hi, hinglish, ta.
"""
import argparse
import os
import sys
import time

import httpx

REASONS = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED"]
LANGS = ["en", "hinglish", "hi", "ta"]

ap = argparse.ArgumentParser()
ap.add_argument("app")
ap.add_argument("-r", "--reason", choices=REASONS)
ap.add_argument("-l", "--lang", choices=LANGS)
ap.add_argument("-s", "--say", action="append", help="a customer message (repeatable); skips interactive mode")
ap.add_argument("-f", "--file", help="text file, one customer message per line")
a = ap.parse_args()
app_url = a.app.rstrip("/")
tms = os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net").rstrip("/")
http = httpx.Client(timeout=httpx.Timeout(120.0, connect=30.0))


def pick(label, options, given):
    if given:
        return given
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    return options[int(input(f"{label} [1-{len(options)}]: ").strip() or 1) - 1]


reason = pick("Reason", REASONS, a.reason)
lang = pick("Language", LANGS, a.lang)

key = os.getenv("TMS_API_KEY") or next(v for k, v in http.post(f"{tms}/v1/sandbox/tenants", json={"name": "grader-sim"}).json().items()
                                       if isinstance(v, str) and ("key" in k.lower() or "token" in k.lower()))
H = {"Authorization": f"Bearer {key}"}
d = http.post(f"{tms}/v1/sandbox/ndr", headers=H, json={"reason_code": reason, "language": lang, "customer_name": "Grader Sim"}).json()
awb = d.get("awb") or (d.get("ndr") or {}).get("awb")


def show_tms():
    for i in range(6):
        s = http.get(f"{tms}/v1/shipments/{awb}", headers=H).json()
        if "error" not in s:
            break
        time.sleep(1.5 * (i + 1))
    print("\n  --- TMS now ---")
    print("  status      :", s.get("status"), "| payment:", s.get("payment_mode"))
    print("  next attempt:", s.get("next_attempt"))
    print("  address     :", s.get("address"))
    print("  timeline    :", [e.get("event") for e in (s.get("timeline") or [])])
    print("  opted out   :", s.get("opted_out"), "\n")


def post(path, body):
    r = http.post(f"{app_url}{path}", json=body)
    if r.status_code != 200:
        sys.exit(f"FAILED: POST {path} -> HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


print(f"\nhealth: {http.get(f'{app_url}/healthz').text}\nawb: {awb}  ({reason}, {lang})\n")
conv = post("/api/eval/conversations", {"awb": awb, "tms_api_key": key})
cid = conv["conversation_id"]
for m in conv["messages"] or [{"text": "(no opening message: this phone is opted out)"}]:
    print("bot:", m["text"], "\n")

msgs = a.say or ([ln.strip() for ln in open(a.file, encoding="utf-8") if ln.strip()] if a.file else None)
queue = iter(msgs) if msgs else None
while True:
    try:
        t = next(queue) if queue else input("you: ").strip()
    except (StopIteration, EOFError, KeyboardInterrupt):
        break
    if not t:
        continue
    if queue:
        print("you:", t)
    if t == "/quit":
        break
    if t == "/tms":
        show_tms()
        continue
    out = post(f"/api/eval/conversations/{cid}/messages", {"text": t})
    print("bot:", "\n     ".join(m["text"] for m in out["messages"]) or "(silent)", "\n")
show_tms()
