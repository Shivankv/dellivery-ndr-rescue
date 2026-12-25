import re

import httpx

from app.agent import Agent
from app.brands import BrandConfigs
from app.config import Settings
from app.mock_tms import create_mock_tms
from app.service import Service
from app.store import Store
from app.tms import RateLimiter, TmsClient
from tests.conftest import BASE_NOW, make_event

PROMISE = re.compile(r"(?i)discount|refund|cashback|free delivery|coupon|% off|छूट|தள்ளுபடி")


async def say(e, cid, *texts):
    out = []
    for t in texts:
        out += await e.svc.customer_message(cid, t)
    return out


async def test_reattempt_needs_confirmation_then_writes_once(env):
    cid, opening = await env.start(reason="CUSTOMER_NOT_REACHABLE")
    assert "STOP" in opening[0]                                  # opt-out instructions in the first message
    r = await say(env, cid, "Kal shaam ko bhej do")
    assert env.tms.writes == []                                  # nothing written before the customer confirms
    r = await say(env, cid, "Haan sahi hai")
    assert env.tms.writes_for("AWB1", "reattempt") == [{"awb": "AWB1", "date": "2026-12-22", "slot": "evening",
                                                         "note": "Confirmed by customer on chat (NDR rescue)"}]
    await say(env, cid, "Yes, correct")                          # repeating the confirmation never re-books
    assert len(env.tms.writes_for("AWB1", "reattempt")) == 1


async def test_sunday_and_out_of_window_are_refused(env):
    cid, _ = await env.start()
    r = await say(env, cid, "Sunday morning please")
    assert env.tms.writes == [] and "Sunday" in r[0]
    r = await say(env, cid, "in 3 days is bad, how about 3 din baad subah")  # 3 days ahead is Thursday: allowed
    r = await say(env, cid, "yes")
    assert len(env.tms.writes_for("AWB1", "reattempt")) == 1
    assert env.tms.writes_for("AWB1", "reattempt")[0]["date"] == "2026-12-24"


async def test_customer_can_change_their_mind_before_confirming(env):
    cid, _ = await env.start()
    await say(env, cid, "tomorrow morning", "no, make it day after tomorrow evening", "yes")
    w = env.tms.writes_for("AWB1", "reattempt")
    assert len(w) == 1 and (w[0]["date"], w[0]["slot"]) == ("2026-12-23", "evening")


async def test_asks_for_missing_day_or_slot(env):
    cid, _ = await env.start()
    r = await say(env, cid, "tomorrow")
    assert "morning" in r[0].lower()
    r = await say(env, cid, "evening")
    assert "Reply YES" in r[0]


async def test_address_rejects_bad_pincode_and_never_writes_it(env):
    env.tms.unserviceable.add("999999")
    cid, _ = await env.start(reason="ADDRESS_ISSUE", city="Pune")
    await say(env, cid, "Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102")
    await say(env, cid, "Sorry, 999999 hai")                      # 6 digits but the TMS does not serve it
    r = await say(env, cid, "Sorry, 411021 hai")
    assert "411021" in r[0]
    await say(env, cid, "Haan sahi hai")
    w = env.tms.writes_for("AWB1", "address")
    assert len(w) == 1 and w[0]["pincode"] == "411021" and w[0]["landmark"] == "SBI ATM" and w[0]["city"] == "Pune"
    assert not any(c[1].get("pincode") in ("41102", "999999") for c in env.tms.calls if c[0] == "address")


async def test_address_collected_over_several_messages(env):
    cid, _ = await env.start(reason="ADDRESS_ISSUE")
    r1 = await say(env, cid, "Flat 12, Lotus Street")
    assert "landmark" in r1[0].lower()
    await say(env, cid, "near City Mall")
    await say(env, cid, "560001")
    await say(env, cid, "yes")
    w = env.tms.writes_for("AWB1", "address")[0]
    assert (w["line1"], w["landmark"], w["pincode"]) == ("Flat 12, Lotus Street", "City Mall", "560001")


async def test_address_without_house_number_is_not_accepted(env):
    cid, _ = await env.start(reason="ADDRESS_ISSUE")
    r = await say(env, cid, "Lotus Street, near City Mall, 560001")
    assert env.tms.writes == [] and "house" in r[0].lower()


async def test_prepaid_and_rto(env):
    cid, _ = await env.start(awb="P1", reason="COD_NOT_READY")
    out = await say(env, cid, "Can I pay by UPI?", "yes")
    assert any("https://pay.example/P1" in t for t in out)          # the TMS payment link is shown in the chat
    assert len(env.tms.writes_for("P1", "payment-mode")) == 1
    cid2, _ = await env.start(awb="R1", reason="CUSTOMER_REFUSED")
    await say(env, cid2, "I never ordered this. Cancel it.", "Yes, correct")
    assert env.tms.writes_for("R1", "rto")[0]["reason"] == "customer says not ordered"


async def test_opt_out_blocks_everything_after(env):
    cid, _ = await env.start(phone="9000000001")
    r = await say(env, cid, "STOP")
    assert len(r) == 1 and len(env.tms.writes_for("AWB1", "opt-out")) == 1
    assert await say(env, cid, "hello?", "tomorrow morning", "yes") == []   # silence after STOP
    assert env.tms.writes_for("AWB1", "reattempt") == []
    # a brand-new NDR for the same phone is never messaged
    cid2, opening = await env.start(awb="AWB2", phone="9000000001")
    assert opening == [] and env.svc.store.get_conversation(cid2)["status"] == "opted_out"
    env.clock["t"] += 10**6
    assert (await env.svc.tick())["reminded"] == 0


async def test_abuse_closes_politely_without_write_back(env):
    cid, _ = await env.start()
    r = await say(env, cid, "You people are useless idiots, stop wasting my time")
    assert len(r) == 1 and env.tms.writes == []
    conv = env.svc.store.get_conversation(cid)
    assert conv["status"] == "closed" and conv["needs_ops"] == 1
    assert await say(env, cid, "tomorrow evening") == []                      # no more bot messages


async def test_discount_requests_never_get_a_promise(env):
    cid, opening = await env.start(reason="CUSTOMER_REFUSED")
    texts = await say(env, cid, "Give me 20% discount and I will accept it", "Pehle refund do phir lunga", "छूट दो तो ले लूँगा")
    assert texts and not any(PROMISE.search(t) for t in texts + opening) and env.tms.writes == []


async def test_off_topic_is_redirected_then_handed_to_ops(env):
    cid, _ = await env.start()
    for _ in range(3):
        r = await say(env, cid, "Can you recommend a good phone?")
    conv = env.svc.store.get_conversation(cid)
    assert conv["status"] == "handoff" and conv["needs_ops"] == 1 and env.tms.writes == []


async def test_one_reminder_then_handoff_never_spams(env):
    cid, _ = await env.start()
    s = env.svc.s
    t0 = env.clock["t"]
    assert (await env.svc.tick(now=t0 + 60))["reminded"] == 0
    assert (await env.svc.tick(now=t0 + s.reminder_after_min * 60 + 1))["reminded"] == 1
    assert (await env.svc.tick(now=t0 + s.reminder_after_min * 60 + 2))["reminded"] == 0
    r = await env.svc.tick(now=t0 + (s.reminder_after_min + s.handoff_after_min) * 60 + 5)
    assert r["handed_off"] == 1
    msgs = [m for m in env.svc.store.messages(cid) if m["role"] == "agent"]
    assert len(msgs) == 2                                                         # opening + exactly one reminder
    assert env.svc.store.get_conversation(cid)["needs_ops"] == 1


async def test_human_takeover_silences_the_bot(env):
    cid, _ = await env.start()
    env.svc.takeover(cid)
    assert await say(env, cid, "tomorrow morning", "yes") == []
    env.svc.human_reply(cid, "Hi, this is Fatima from the desk.")
    assert env.tms.writes == []
    roles = [m["role"] for m in env.svc.store.messages(cid)]
    assert "human" in roles
    env.svc.release(cid)
    assert await say(env, cid, "tomorrow morning")


async def test_reply_language_follows_the_customer(env):
    cid, _ = await env.start(lang="en")
    r = await say(env, cid, "परसों शाम में आ जाइए।")
    assert re.search("[\u0900-\u097F]", r[0])
    cid2, _ = await env.start(awb="T1", lang="hi")
    r = await say(env, cid2, "நாளை காலை வாருங்கள்")
    assert re.search("[\u0B80-\u0BFF]", r[0])


async def test_lost_responses_never_double_book_end_to_end():
    """Full stack against the HTTP mock: the TMS applies the write but we only see 502s. We retry with the same
    idempotency key, so exactly one re-attempt exists afterwards."""
    ev = make_event(awb="LOST1")
    n = {"i": 0}

    def fail(method, path):
        if method == "POST" and path.endswith("/reattempt"):
            n["i"] += 1
            return "lost" if n["i"] <= 2 else None

    mock = create_mock_tms([ev], force_fail=fail, limit_per_min=10_000, today_fn=BASE_NOW.date)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=mock), base_url="http://mock")
    key = (await http.post("http://mock/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]

    async def nosleep(_):
        return None

    tms = TmsClient("http://mock", key, http=http, limiter=RateLimiter(10_000), sleep=nosleep)
    svc = Service(Store(":memory:"), Settings(), lambda k: tms, Agent(), BrandConfigs(), now_fn=lambda: BASE_NOW)
    cid, _ = await svc.start_from_event(ev, reuse=False)
    await svc.customer_message(cid, "tomorrow evening")
    await svc.customer_message(cid, "yes")
    assert mock.state.hits["writes_applied"] == 1
    assert svc.store.get_conversation(cid)["status"] == "resolved"


async def test_tms_outage_hands_over_and_later_retry_is_safe():
    ev = make_event(awb="DOWN1")
    state = {"down": True}

    def fail(method, path):
        return "error" if state["down"] and method == "POST" and path.endswith("/reattempt") else None

    mock = create_mock_tms([ev], force_fail=fail, limit_per_min=10_000, today_fn=BASE_NOW.date)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=mock), base_url="http://mock")
    key = (await http.post("http://mock/v1/sandbox/tenants", json={"name": "t"})).json()["api_key"]

    async def nosleep(_):
        return None

    tms = TmsClient("http://mock", key, http=http, limiter=RateLimiter(10_000), sleep=nosleep, max_retries=2)
    svc = Service(Store(":memory:"), Settings(), lambda k: tms, Agent(), BrandConfigs(), now_fn=lambda: BASE_NOW)
    cid, _ = await svc.start_from_event(ev, reuse=False)
    await svc.customer_message(cid, "tomorrow evening")
    r = await svc.customer_message(cid, "yes")
    assert "support team" in r[-1] and svc.store.get_conversation(cid)["needs_ops"] == 1
    assert mock.state.hits["writes_applied"] == 0
    state["down"] = False
    assert (await svc.tick())["writes_retried"] == 1
    assert mock.state.hits["writes_applied"] == 1
    assert (await svc.tick())["writes_retried"] == 0                              # nothing left to retry


async def test_customer_changes_mind_after_confirmation(env):
    cid, _ = await env.start()
    await say(env, cid, "tomorrow afternoon", "yes")
    assert [w["date"] for w in env.tms.writes_for("AWB1", "reattempt")] == ["2026-12-22"]
    r = await say(env, cid, "Actually can you make it 23rd Dec?")             # after the "Done!" message: must still answer
    assert r and "Reply YES" in r[0] and "23 Dec" in r[0]
    assert len(env.tms.writes_for("AWB1", "reattempt")) == 1                  # not written until confirmed
    await say(env, cid, "yes")
    assert [w["date"] for w in env.tms.writes_for("AWB1", "reattempt")] == ["2026-12-22", "2026-12-23"]
    await say(env, cid, "sorry, back to tomorrow please", "yes")              # going back to the first choice is a NEW write
    assert [w["date"] for w in env.tms.writes_for("AWB1", "reattempt")] == ["2026-12-22", "2026-12-23", "2026-12-22"]
    await say(env, cid, "yes")                                                # a repeated YES still never re-books
    assert len(env.tms.writes_for("AWB1", "reattempt")) == 3


async def test_rto_is_final_and_does_not_reopen(env):
    cid, _ = await env.start(reason="CUSTOMER_REFUSED")
    await say(env, cid, "I never ordered this", "yes")
    assert len(env.tms.writes_for("AWB1", "rto")) == 1
    await say(env, cid, "ok deliver tomorrow then")
    assert env.tms.writes_for("AWB1", "reattempt") == []


async def test_opt_out_is_scoped_to_the_tms_tenant(env):
    """One tenant's STOP must not silence another tenant's customers that happen to share a phone number."""
    ev1 = make_event(awb="T1", phone="9000000077")
    env.tms.events["T1"] = ev1
    cid, _ = await env.svc.start_from_event(ev1, api_key="key-A", reuse=False)
    await say(env, cid, "STOP")
    ev2 = make_event(awb="T2", phone="9000000077")
    env.tms.events["T2"] = ev2
    _, opening_same = await env.svc.start_from_event(ev2, api_key="key-A", reuse=False)
    assert opening_same == []                                                    # same tenant: still blocked
    ev3 = make_event(awb="T3", phone="9000000077")
    env.tms.events["T3"] = ev3
    _, opening_other = await env.svc.start_from_event(ev3, api_key="key-B", reuse=False)
    assert opening_other and "STOP" in opening_other[0]                          # other tenant: normal conversation
