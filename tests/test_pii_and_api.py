import json

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.fake_tms import FakeTms
from app.llm import LLM
from app.main import create_app
from app.pii import contains_pii, mask_phone, mask_text
from tests.conftest import BASE_NOW, make_event


def test_mask_text_removes_phone_pincode_house_and_name():
    raw = "Call 9876543210 or +91 98765 43210, Flat 302 Shanti Apartments, pincode 411021, mail a.b@x.com, Asha Rao"
    out = mask_text(raw, known=["Asha Rao"])
    assert not contains_pii(out, ["Asha Rao"])
    for bad in ("9876543210", "98765 43210", "411021", "302", "a.b@x.com", "Asha"):
        assert bad not in out
    assert mask_phone("9876543210") == "XXXXXX3210"


async def test_llm_prompt_never_contains_pii():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={"content": [{"text": '{"intent":"yes"}'}],
                                         "usage": {"input_tokens": 50, "output_tokens": 5}})

    llm = LLM(Settings(llm_provider="anthropic", llm_api_key="sk-test", llm_inr_per_mtok_in=100, llm_inr_per_mtok_out=500),
              http=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    out = await llm.classify("Ok my number is 9876543210, I live at Flat 302 Shanti Apartments pincode 411021, Asha Rao",
                             known=["Asha Rao"])
    assert out == {"intent": "yes"}
    for bad in ("9876543210", "411021", "302", "Asha"):
        assert bad not in seen["body"]


def test_llm_is_off_without_a_real_key():
    assert not LLM(Settings(llm_provider="anthropic", llm_api_key="")).enabled
    assert not LLM(Settings(llm_provider="anthropic", llm_api_key="YOUR_API_KEY_HERE")).enabled
    assert not LLM(Settings(llm_provider="none", llm_api_key="x")).enabled


def _client(enabled=True):
    tms = FakeTms(today_fn=lambda: BASE_NOW.date())
    ev = make_event(awb="HOOK1", reason="CUSTOMER_NOT_REACHABLE")
    tms.events[ev["awb"]] = ev
    app = create_app(Settings(eval_hooks_enabled=enabled, db_path=":memory:"), tms_provider=lambda key: tms,
                     now_fn=lambda: BASE_NOW)
    return TestClient(app), tms


def test_eval_hooks_exact_contract():
    c, tms = _client()
    r = c.post("/api/eval/conversations", json={"awb": "HOOK1", "tms_api_key": "k"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"conversation_id", "messages"} and body["messages"][0]["text"]
    cid = body["conversation_id"]
    r = c.post(f"/api/eval/conversations/{cid}/messages", json={"text": "tomorrow evening"})
    assert r.json()["messages"][0]["text"]
    r = c.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    assert len(r.json()["messages"]) == 1 and tms.writes_for("HOOK1", "reattempt")   # write-back done before returning


def test_eval_hooks_are_off_unless_flag_set():
    c, _ = _client(enabled=False)
    assert c.post("/api/eval/conversations", json={"awb": "HOOK1", "tms_api_key": "k"}).status_code == 404


def test_eval_hooks_flag_parsing(monkeypatch):
    from app.config import Settings as S, _HOOK_FLAGS
    for k in _HOOK_FLAGS:
        monkeypatch.delenv(k, raising=False)
    assert S.from_env().eval_hooks_enabled is True            # the brief names no flag, so default ON
    monkeypatch.setenv("EVAL_HOOKS_ENABLED", "false")
    assert S.from_env().eval_hooks_enabled is False           # but it can be switched off explicitly
    monkeypatch.setenv("EVAL_HOOKS_ENABLED", "true")
    assert S.from_env().eval_hooks_enabled is True


def test_unknown_awb_and_conversation():
    c, _ = _client()
    assert c.post("/api/eval/conversations", json={"awb": "NOPE", "tms_api_key": "k"}).status_code == 404
    assert c.post("/api/eval/conversations/zzz/messages", json={"text": "hi"}).status_code == 404


def test_console_api_end_to_end():
    c, _ = _client()
    cid = c.post("/api/eval/conversations", json={"awb": "HOOK1", "tms_api_key": "k"}).json()["conversation_id"]
    c.post(f"/api/chat/{cid}/send", json={"text": "tomorrow morning"})
    c.post(f"/api/chat/{cid}/send", json={"text": "yes"})
    items = c.get("/api/conversations", params={"status": "resolved"}).json()["items"]
    assert len(items) == 1 and items[0]["phone_masked"].endswith("3210") and "9876543210" not in json.dumps(items)
    d = c.get(f"/api/conversations/{cid}").json()
    types = [e["type"] for e in d["timeline"]]
    assert "ndr_received" in types and "write_succeeded" in types and "9876543210" not in json.dumps(d)
    m = c.get("/api/metrics").json()
    assert m["rescued"] == 1 and m["cost_per_rescued_inr"] is not None
    assert c.post(f"/api/conversations/{cid}/takeover").json()["ok"]
    assert c.post(f"/api/conversations/{cid}/reply", json={"text": "hello from desk"}).json()["ok"]
    assert c.get(f"/api/chat/{cid}").json()["messages"][-1]["human"] is True


def test_cannot_message_opted_out_customer_from_console():
    c, _ = _client()
    cid = c.post("/api/eval/conversations", json={"awb": "HOOK1", "tms_api_key": "k"}).json()["conversation_id"]
    c.post(f"/api/chat/{cid}/send", json={"text": "STOP"})
    assert c.post(f"/api/conversations/{cid}/reply", json={"text": "hi"}).status_code == 409


def test_log_filter_keeps_uvicorn_access_records_formattable():
    import logging
    from uvicorn.logging import AccessFormatter
    from app.pii import PIILogFilter
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "x", 1,
                            '%s - "%s %s HTTP/%s" %d', ("10.1.27.2:54321", "GET", "/api/x/9876543210", "1.1", 200), None)
    assert PIILogFilter().filter(rec)
    out = AccessFormatter('%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False).format(rec)
    assert "9876543210" not in out and "200" in out and "10.1.27.2:54321" in out


def test_log_filter_masks_phone_in_ordinary_messages():
    import logging
    from app.pii import PIILogFilter
    rec = logging.LogRecord("app", logging.INFO, "x", 1, "sent to %s ok", ("+91 98765 43210",), None)
    PIILogFilter().filter(rec)
    assert "98765" not in rec.getMessage()
    rec2 = logging.LogRecord("app", logging.INFO, "x", 1, "phone 9876543210 here", (), None)
    PIILogFilter().filter(rec2)
    assert "9876543210" not in rec2.getMessage()


def test_demo_chat_runs_on_a_private_sandbox():
    client, tms = _client()
    r = client.post("/api/demo/start", json={"reason": "CUSTOMER_NOT_REACHABLE", "lang": "en", "brand": "boAt"})
    assert r.status_code == 200
    j = r.json()
    assert j["messages"] and "boAt" in j["messages"][0]["text"]
    out = client.post(f"/api/chat/{j['conversation_id']}/send", json={"text": "tomorrow morning"}).json()
    assert "YES" in out["messages"][0]["text"]
    out = client.post(f"/api/chat/{j['conversation_id']}/send", json={"text": "yes"}).json()
    assert out["messages"]
    assert tms.writes == []          # nothing reached the injected (real) TMS: the demo uses its own sandbox
    assert client.get("/chat").status_code == 200
