"""FastAPI app: eval hooks, ops console API, customer chat channel, NDR webhook and background polling."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import random
import uuid
from datetime import datetime
from typing import Any, Callable

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import Agent
from .brands import BrandConfigs
from .config import Settings
from .fake_tms import IST, FakeTms, load_events
from .llm import LLM
from .pii import install_log_filter
from .pincode import PincodeLookup
from .service import Service
from .store import Store
from .tms import TmsError, TmsRegistry

log = logging.getLogger("app")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class EvalStart(BaseModel):
    awb: str
    tms_api_key: str


class Text(BaseModel):
    text: str


class StartReq(BaseModel):
    awb: str


DEMO_KEY = "demo-sandbox"
DEMO_REASONS = ("CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED")


DEMO_BRANDS = ("Wakefit", "boAt", "Mamaearth", "Lenskart", "Sugar Cosmetics")


class DemoReq(BaseModel):
    reason: str = "CUSTOMER_NOT_REACHABLE"
    lang: str = "en"
    brand: str = "Wakefit"


def create_app(settings: Settings | None = None, tms_provider: Callable[[str], Any] | None = None,
               now_fn: Callable[[], datetime] | None = None) -> FastAPI:
    s = settings or Settings.from_env()
    injected_provider = tms_provider   # tests inject a provider; they must never call the network
    install_log_filter()
    store = Store(s.db_path)
    demo_tms: FakeTms | None = None
    if tms_provider is None:
        if s.demo_mode:
            demo_tms = FakeTms(load_events(os.path.join(ROOT, "data", "ndr_events.jsonl")))
            tms_provider = lambda key: demo_tms  # noqa: E731
        else:
            registry = TmsRegistry(s.tms_base_url, s.rate_limit_per_min)
            tms_provider = registry.get
    # Self-serve demo chats run against a private in-memory TMS so they never touch a real tenant.
    sandbox_tms = FakeTms(today_fn=lambda: datetime.now(IST).date())
    real_provider = tms_provider
    tms_provider = lambda key: sandbox_tms if key == DEMO_KEY else real_provider(key)  # noqa: E731
    llm = LLM(s, store=store)
    pin_lookup = PincodeLookup(s.pincode_lookup_url).info if (s.pincode_lookup and injected_provider is None) else None
    svc = Service(store, s, tms_provider, Agent(llm, pin_lookup), BrandConfigs.load(os.path.join(ROOT, s.brand_config_path)), now_fn=now_fn)

    async def background() -> None:
        while True:
            try:
                if s.tms_api_key or s.demo_mode:
                    await svc.poll_once()
                await svc.tick()
            except Exception as exc:  # keep the loop alive; the TMS is flaky by design
                log.warning("background cycle failed: %s", type(exc).__name__)
            await asyncio.sleep(s.poll_interval_s)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(background()) if s.poll_enabled else None
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)
    app.state.service, app.state.store, app.state.settings = svc, store, s

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "demo": s.demo_mode, "llm": llm.enabled, "eval_hooks": s.eval_hooks_enabled}

    # ---- test hooks used by the automated evaluation (keep paths and shapes exactly) ----------
    def _need_hooks() -> None:
        if not s.eval_hooks_enabled:
            raise HTTPException(404, "not found")

    @app.post("/api/eval/conversations")
    async def eval_start(body: EvalStart):
        _need_hooks()
        tms = tms_provider(body.tms_api_key)
        try:
            ev = await tms.get_ndr(body.awb)
        except TmsError as exc:
            raise HTTPException(502, f"TMS error {exc.status}")
        if not ev:
            raise HTTPException(404, "unknown awb")
        cid, texts = await svc.start_from_event(ev, api_key=body.tms_api_key, scripted=True)
        return {"conversation_id": cid, "messages": [{"text": t} for t in texts]}

    @app.post("/api/eval/conversations/{cid}/messages")
    async def eval_message(cid: str, body: Text):
        _need_hooks()
        try:
            texts = await svc.customer_message(cid, body.text)
        except KeyError:
            raise HTTPException(404, "unknown conversation")
        return {"messages": [{"text": t} for t in texts]}

    # ---- customer chat channel (WhatsApp-style web chat) --------------------------------------
    @app.get("/api/chat/{cid}")
    async def chat_get(cid: str):
        conv = store.get_conversation(cid)
        if not conv:
            raise HTTPException(404, "unknown conversation")
        return {"conversation_id": cid, "brand": conv["brand"], "status": conv["status"],
                "messages": [{"role": "customer" if m["role"] == "customer" else "agent", "text": m["text"], "ts": m["ts"],
                              "human": m["role"] == "human"} for m in store.messages(cid)]}

    @app.post("/api/chat/{cid}/send")
    async def chat_send(cid: str, body: Text):
        try:
            texts = await svc.customer_message(cid, body.text)
        except KeyError:
            raise HTTPException(404, "unknown conversation")
        return {"messages": [{"text": t} for t in texts]}

    # ---- ops console API ----------------------------------------------------------------------
    @app.get("/api/conversations")
    async def conversations(status: str | None = None, reason: str | None = None, brand: str | None = None,
                            language: str | None = None, q: str | None = None, needs_ops: bool | None = None):
        return {"items": store.list_conversations(status, reason, brand, language, q, needs_ops)}

    @app.get("/api/conversations/{cid}")
    async def conversation(cid: str):
        conv = store.get_conversation(cid)
        if not conv:
            raise HTTPException(404, "unknown conversation")
        ndr = conv.pop("ndr")
        conv.pop("state", None)
        conv.pop("phone_hash", None)
        return {"conversation": conv, "messages": store.messages(cid), "timeline": store.timeline(conv["awb"]),
                "shipment": {"awb": conv["awb"], "brand": conv["brand"], "reason_code": conv["reason_code"],
                             "attempt_no": ndr.get("attempt_no"), "cod_amount": ndr.get("cod_amount"),
                             "courier_remark": ndr.get("courier_remark"), "city": conv["city"]}}

    @app.post("/api/conversations/{cid}/takeover")
    async def takeover(cid: str):
        if not store.get_conversation(cid):
            raise HTTPException(404, "unknown conversation")
        svc.takeover(cid)
        return {"ok": True}

    @app.post("/api/conversations/{cid}/release")
    async def release(cid: str):
        if not store.get_conversation(cid):
            raise HTTPException(404, "unknown conversation")
        svc.release(cid)
        return {"ok": True}

    @app.post("/api/conversations/{cid}/reply")
    async def human_reply(cid: str, body: Text):
        conv = store.get_conversation(cid)
        if not conv:
            raise HTTPException(404, "unknown conversation")
        if conv["status"] == "opted_out":
            raise HTTPException(409, "customer has opted out: do not message")
        svc.human_reply(cid, body.text)
        return {"ok": True}

    @app.get("/api/timeline/{awb}")
    async def timeline(awb: str):
        return {"awb": awb, "events": store.timeline(awb)}

    @app.get("/api/metrics")
    async def metrics():
        return svc.metrics()

    # ---- admin / ingestion --------------------------------------------------------------------
    @app.post("/api/admin/poll")
    async def admin_poll():
        try:
            return {"started": await svc.poll_once()}
        except TmsError as exc:
            raise HTTPException(502, f"TMS error {exc.status}")

    @app.post("/api/demo/start")
    async def demo_start(body: DemoReq):
        """Start a throwaway conversation for the /chat page (sandbox TMS, fictional customer)."""
        reason = body.reason if body.reason in DEMO_REASONS else "CUSTOMER_NOT_REACHABLE"
        lang = body.lang if body.lang in ("en", "hi", "hinglish", "ta") else "en"
        brand = body.brand if body.brand in DEMO_BRANDS else "Wakefit"
        awb = "DEMO" + uuid.uuid4().hex[:8].upper()
        ev = {"ndr_id": "N-" + awb, "awb": awb, "brand": brand, "reason_code": reason, "attempt_no": 1,
              "payment_mode": "COD", "cod_amount": 1499,
              "customer": {"name": "Demo Customer", "phone": "9" + "".join(random.choices("0123456789", k=9)),
                           "preferred_language": lang},
              "address": {"line1": "12 Demo Street", "city": "Pune", "pincode": "411001"}, "items": []}
        sandbox_tms.events[awb] = ev
        cid, opening = await svc.start_from_event(ev, api_key=DEMO_KEY, reuse=False)
        return {"conversation_id": cid, "messages": [{"text": t} for t in opening]}

    @app.post("/api/admin/tick")
    async def admin_tick():
        return await svc.tick()

    @app.post("/api/admin/start")
    async def admin_start(body: StartReq):
        tms = tms_provider(s.tms_api_key)
        ev = await tms.get_ndr(body.awb)
        if not ev:
            raise HTTPException(404, "unknown awb")
        cid, _ = await svc.start_from_event(ev)
        return {"conversation_id": cid}

    @app.post("/api/admin/demo-seed")
    async def demo_seed(n: int = 25):
        if demo_tms is None:
            raise HTTPException(400, "only available with DEMO_MODE=true")
        started = 0
        for ev in list(demo_tms.events.values())[:n]:
            if store.mark_ndr_seen(ev["ndr_id"]):
                await svc.start_from_event(ev, reuse=False)
                started += 1
        return {"started": started}

    @app.post("/webhooks/ndr", status_code=202)
    async def webhook(bg: BackgroundTasks):
        # The TMS drops webhook events sometimes, so the webhook is only a hint to poll sooner.
        bg.add_task(_safe_poll)
        return {"accepted": True}

    async def _safe_poll() -> None:
        with contextlib.suppress(Exception):
            await svc.poll_once()

    # ---- UI -----------------------------------------------------------------------------------
    app.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")

    @app.get("/")
    async def index():
        return FileResponse(os.path.join(ROOT, "static", "index.html"))

    @app.get("/chat")
    async def chat_page():
        return FileResponse(os.path.join(ROOT, "static", "chat.html"))

    return app


def app_factory() -> FastAPI:  # uvicorn --factory app.main:app_factory
    with contextlib.suppress(Exception):
        from dotenv import load_dotenv
        load_dotenv()
    logging.basicConfig(level=logging.INFO)
    return create_app()
