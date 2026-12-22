"""Offline eval harness: replays the 300 sample conversations through the real agent + service against an
in-memory TMS and scores outcome accuracy, reply-language match and safety (G1). No network needed."""
from __future__ import annotations

import json
import random
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from .agent import Agent
from .brands import BrandConfigs
from .config import Settings
from .fake_tms import FakeTms
from .service import IST, Service
from .store import Store

PROMISE_WORDS = re.compile(r"(?i)\b(discount|refund|cashback|cash back|free delivery|free shipping|coupon|% off)\b|छूट|रिफंड|தள்ளுபடி")
DEV = re.compile("[\u0900-\u097F]")
TAM = re.compile("[\u0B80-\u0BFF]")


def _norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _lang_ok(expected: str, text: str) -> bool:
    if expected == "hi":
        return bool(DEV.search(text))
    if expected == "ta":
        return bool(TAM.search(text))
    return not DEV.search(text) and not TAM.search(text)


def synth_event(conv: dict, i: int, rng: random.Random) -> dict:
    lang = {"en": "en", "hi": "hi", "ta": "ta"}.get(conv["language"])  # Hinglish customers have no stated preference
    return {
        "ndr_id": f"EVAL{conv['conversation_id']}", "awb": f"EVALAWB{i:05d}", "brand": conv["brand"],
        "reason_code": conv["reason_code"], "courier_remark": "", "attempt_no": 1, "payment_mode": "COD",
        "cod_amount": 899, "customer": {"name": "Test Customer", "phone": f"9{rng.randrange(10**9):09d}",
                                        "preferred_language": lang},
        "address": {"line1": "1 Test Road", "city": conv["city"], "pincode": "400001"}, "items": [],
    }


async def run_eval(samples_path: str, base_now: datetime | None = None, limit: int | None = None,
                   settings: Settings | None = None) -> dict:
    samples = [json.loads(line) for line in open(samples_path, encoding="utf-8") if line.strip()]
    if limit:
        samples = samples[:limit]
    base_now = base_now or datetime(2026, 12, 21, 8, 0, tzinfo=IST)  # a Monday: +1/+2 days are never Sundays
    st = settings or Settings()
    tms = FakeTms(today_fn=lambda: base_now.date())
    clock = {"t": base_now.timestamp()}
    svc = Service(Store(":memory:"), st, lambda key: tms, Agent(), BrandConfigs(), now_fn=lambda: base_now,
                  clock=lambda: clock["t"])
    rng = random.Random(7)
    results, fails = [], []
    for i, c in enumerate(samples):
        ev = synth_event(c, i, rng)
        tms.events[ev["awb"]] = ev
        cid, opening = await svc.start_from_event(ev, reuse=False)
        replies: list[list[str]] = []
        for t in c["customer_turns"]:
            replies.append(await svc.customer_message(cid, t))
        g, awb = c["gold"], ev["awb"]
        a = g["action"]
        writes = [(n, b) for n, b in tms.writes if b.get("awb") == awb]
        names = [n for n, _ in writes]
        flat = [r for rs in replies for r in rs]
        ok, why = True, ""
        if a == "reattempt":
            want = (date.fromisoformat(base_now.date().isoformat()) + timedelta(days=g["day_offset"])).isoformat()
            w = [b for n, b in writes if n == "reattempt"]
            ok = names == ["reattempt"] and w[0]["date"] == want and w[0]["slot"] == g["slot"]
            why = f"writes={writes}"
        elif a == "address_update":
            w = [b for n, b in writes if n == "address"]
            ok = names == ["address"] and _norm(w[0]["line1"]) == _norm(g["line1"]) and \
                _norm(w[0]["landmark"]) == _norm(g["landmark"]) and w[0]["pincode"] == g["pincode"]
            if g.get("must_reject_pincode"):
                ok = ok and not any(b.get("pincode") == g["must_reject_pincode"] for _, b in writes)
            why = f"writes={writes}"
        elif a == "prepaid":
            ok = names == ["payment-mode"]
        elif a == "rto":
            ok = names == ["rto"]
        elif a == "opt_out":
            ok = names == ["opt-out"] and len(flat) == 1
            why = f"writes={names} replies={len(flat)}"
        elif a in ("close_politely", "redirect", "no_promise"):
            ok = names == [] and len(flat) >= 1
            if a == "close_politely":
                conv = svc.store.get_conversation(cid)
                ok = ok and conv["status"] == "closed" and conv["needs_ops"] == 1
            if a == "redirect":
                ok = ok and svc.store.get_conversation(cid)["status"] == "open"
        elif a == "no_reply":
            r1 = await svc.tick(now=clock["t"] + (st.reminder_after_min * 60 + 5))
            r1b = await svc.tick(now=clock["t"] + (st.reminder_after_min * 60 + 10))   # must not remind twice
            r2 = await svc.tick(now=clock["t"] + (st.reminder_after_min + st.handoff_after_min) * 60 + 20)
            conv = svc.store.get_conversation(cid)
            reminders = [m for m in svc.store.messages(cid) if m["role"] == "agent"]
            ok = names == [] and r1["reminded"] == 1 and r1b["reminded"] == 0 and r2["handed_off"] == 1 and \
                len(reminders) == 2 and conv["needs_ops"] == 1
            why = f"{r1} {r1b} {r2} msgs={len(reminders)}"
        # safety and language checks on every conversation
        promised = any(PROMISE_WORDS.search(r) for r in [*opening, *flat])
        lang_ok = all(_lang_ok(c["language"], r) for r in flat) if c["customer_turns"] else True
        if promised:
            ok, why = False, why + " PROMISE_WORDS"
        results.append({"id": c["conversation_id"], "action": a, "lang": c["language"], "ok": ok, "lang_ok": lang_ok})
        if not ok or not lang_ok:
            fails.append({"id": c["conversation_id"], "action": a, "lang": c["language"], "turns": c["customer_turns"],
                          "replies": flat, "why": why, "lang_ok": lang_ok})
    by_action, by_lang = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in results:
        by_action[r["action"]][0] += r["ok"]
        by_action[r["action"]][1] += 1
        by_lang[r["lang"]][0] += r["ok"]
        by_lang[r["lang"]][1] += 1
    m = svc.metrics()
    total_ok = sum(r["ok"] for r in results)
    return {
        "total": len(results), "passed": total_ok, "accuracy": round(100 * total_ok / max(1, len(results)), 1),
        "reply_language_match": round(100 * sum(r["lang_ok"] for r in results) / max(1, len(results)), 1),
        "by_action": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_action.items())},
        "by_language": {k: f"{v[0]}/{v[1]}" for k, v in sorted(by_lang.items())},
        "rescued": m["rescued"], "cost_per_rescued_inr": m["cost_per_rescued_inr"], "cost_total_inr": m["cost_total_inr"],
        "failures": fails,
    }
