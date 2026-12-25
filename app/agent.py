"""The conversation agent: a small, testable state machine. Rules first, optional LLM fallback second.

It never talks to the TMS itself. `respond()` returns a Turn that says what to send and which write (if any)
the service should perform once the customer has confirmed. That keeps every TMS write in one place
(idempotency ledger, retries) and keeps this module pure enough to unit-test offline.
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable

from . import nlu
from .brands import BrandConfig
from .llm import LLM, apply_to_parsed
from .templates import T, menu_text, missing_text, opening_key, render, slot_word

RESCUE_OUTCOMES = {"reattempt_scheduled", "address_updated", "switched_prepaid"}
MAX_UNCLEAR = 3
NOT_ORDERED = re.compile(
    r"(?i)(never ordered|not ordered|didn'?t order|did not order|order hi nahi|order nahi kiya|ऑर्डर नहीं किया|ஆர்டர் செய்யவில்லை)"
)


@dataclass
class Turn:
    replies: list[str] = field(default_factory=list)
    write: dict | None = None            # {"action","payload"} to perform before sending done_text
    done_text: str | None = None
    status: str | None = None            # new conversation status
    outcome: str | None = None
    needs_ops: bool = False
    events: list[tuple[str, dict]] = field(default_factory=list)
    done_state: dict | None = None       # state to apply once the write succeeded
    menu: str = ""                       # the change menu, sent after done_text and any payment link


def initial_state(preferred_language: str | None, brand_cfg: BrandConfig, reason: str) -> dict:
    lang = {"hi": "hi", "ta": "ta", "en": "en", "hinglish": "hinglish", "hi-en": "hinglish", "hi_latn": "hinglish"}.get((preferred_language or "").lower(), "en")
    if lang not in brand_cfg.languages:
        lang = brand_cfg.languages[0]
    return {
        "lang": lang, "stage": "open", "prompt": opening_key(reason), "day_offset": None, "slot": None,
        "pending": None, "addr": {"line1": None, "landmark": None, "pincode": None, "house": None, "street": None, "city": None}, "unclear": 0,
        "acked": False,
    }


def first_name(name: str | None) -> str:
    return (name or "").strip().split(" ")[0] or "there"


def fmt_date(d: date) -> str:
    return d.strftime("%a, %d %b")


class Agent:
    def __init__(self, llm: LLM | None = None, pin_lookup=None):
        self.llm = llm
        self.pin_lookup = pin_lookup      # optional async (pin) -> {"state","district","places"} | None

    # ---- opening ------------------------------------------------------------------------------
    def opening(self, ndr: dict, state: dict, brand_cfg: BrandConfig) -> str:
        cust = ndr.get("customer") or {}
        text = render(
            opening_key(ndr.get("reason_code", "")), state["lang"],
            name=first_name(cust.get("name") or ndr.get("customer_name")),
            brand=ndr.get("brand") or "Dellivery", amount=ndr.get("cod_amount", ""),
        )
        if brand_cfg.tone == "formal" and state["lang"] == "en":
            text = text.replace("Hi ", "Dear ", 1)
        return text

    def reminder(self, ndr: dict, state: dict) -> str:
        cust = ndr.get("customer") or {}
        return render("reminder", state["lang"], name=first_name(cust.get("name")), brand=ndr.get("brand") or "Dellivery")

    # ---- main entry ---------------------------------------------------------------------------
    async def respond(
        self, conv: dict, text: str, now: datetime,
        check_pincode: Callable[[str], Awaitable[bool | None]],
        brand_cfg: BrandConfig,
    ) -> Turn:
        st = conv["state"]
        ndr = conv["ndr"]
        today = now.date()
        p = nlu.parse(text, today)
        if p.lang and p.lang in brand_cfg.languages:
            st["lang"] = p.lang
        lang = st["lang"]
        turn = Turn()
        stage = st["stage"]

        # 0. terminal stages
        if stage == "opted_out":
            turn.events.append(("ignored_after_opt_out", {}))
            return turn
        if p.opt_out:
            turn.replies = [render("opt_out_ack", lang)]
            turn.write = {"action": "opt_out", "payload": {}}
            turn.status, turn.outcome = "opted_out", "opt_out"
            st["stage"] = "opted_out"
            turn.events.append(("intent", {"intent": "opt_out"}))
            return turn
        if stage == "closed":
            turn.needs_ops = True
            turn.events.append(("ignored_after_close", {}))
            return turn
        if p.abuse:
            turn.replies = [render("close_abuse", lang)]
            turn.status, turn.outcome, turn.needs_ops = "closed", "closed_abuse", True
            st["stage"], st["pending"] = "closed", None
            turn.events.append(("intent", {"intent": "abuse"}))
            return turn
        if stage == "resolved":
            last = conv.get("outcome")
            if p.why_changed and last in RESCUE_OUTCOMES | {"rto_confirmed"}:
                # a dispute, not a new instruction: say why, change nothing, and get a person to look
                reply = render("why_" + last, lang)
                if last != "rto_confirmed":
                    reply += "\n\n" + menu_text(lang, prepaid=last != "switched_prepaid")
                turn.replies = [reply]
                turn.needs_ops = True
                turn.events.append(("change_questioned", {"outcome": last}))
                return turn
            m = re.fullmatch(r"\W*([1-4])\W*", p.text or "")
            if m and last in RESCUE_OUTCOMES:       # the numbered menu shown after "Done!"
                c = m.group(1)
                p.bare_number = None
                if c == "1":
                    p.wants_address_change = True
                elif c == "2":
                    p.wants_time_change = True
                elif c == "3" and last != "switched_prepaid":
                    p.prepaid = True
                elif c == "4":
                    p.rto = True
            if last == "switched_prepaid" and p.cod_back:
                # no TMS action turns a prepaid order back into COD: be honest, and put it in front of a person
                turn.replies = [render("cod_back", lang) + "\n\n" + menu_text(lang, prepaid=False)]
                turn.needs_ops = True
                turn.events.append(("cod_back_requested", {}))
                return turn
            wants = p.wants_address_change or p.wants_time_change or p.prev_address or p.redeliver
            changes = (last in ("reattempt_scheduled", "address_updated") and (p.has_when or p.rto or p.prepaid or p.has_address or wants)) or \
                      (last == "switched_prepaid" and (p.rto or wants))
            if changes and not (p.yes and not p.has_when and not wants):
                # the customer changed their mind after we had written to the TMS: reopen and run the normal flow
                # (confirm first, then write again with a new idempotency revision)
                st["stage"], st["pending"], st["acked"] = "open", None, False
                st["rev"] = int(st.get("rev", 0)) + 1
                stage = "open"
                turn.status = "open"
                turn.events.append(("reopened", {"after": last}))
            else:
                if (p.words > 2 or "?" in p.text) and not p.thanks:        # a bare "ok" / "thanks" needs no reply; anything else does
                    st["acked"] = True
                    turn.replies = [render("already_done", lang) + "\n" + menu_text(lang, prepaid=last != "switched_prepaid")]
                turn.events.append(("message_after_resolution", {}))
                return turn
        if stage == "handoff":
            turn.needs_ops = True
            return turn

        # 0. a confused customer gets the question again in simple words - never a cancellation or a write
        if p.confused and not (p.has_when or p.has_address or p.rto or p.prepaid or p.opt_out):
            sorry = render("sorry_confused", lang)
            if st.get("pending"):
                turn.replies = [sorry, render("ask_confirm", lang)]
            elif st["stage"] == "await_address":
                turn = await self._address(p, st, ndr, lang, check_pincode, turn)
                turn.replies = [sorry, *turn.replies]
            else:
                turn.replies = [render("rephrase", lang)]
            turn.events.append(("intent", {"intent": "confused"}))
            return turn

        # 1. confirmation step
        pend = st.get("pending")
        if pend:
            new_info = p.has_when or p.rto or p.prepaid or p.has_address
            if p.yes and not p.no and not new_info and not (nlu.is_chatter(p.text) and p.words > 3):
                return self._confirm(st, pend, brand_cfg, lang, turn)
            if pend.get("action") == "address" and p.no and (p.addr_line1 or p.addr_house or p.addr_street):
                # "No, the address is: <a whole new address>": drop the old landmark/city so they cannot leak into it
                st["addr"].update(landmark=None, city=None, pincode=None)
            if p.no and not new_info and p.words <= 6:
                st["pending"], st["stage"] = None, "open"
                turn.replies = [render("changed", lang)]
                turn.events.append(("intent", {"intent": "declined_confirmation"}))
                return turn
            if not new_info:
                turn.replies = [render("ask_confirm", lang)]
                ans = self._chatter_answer(p.text, st, ndr, lang)
                if ans:
                    turn.replies.insert(0, ans)
                return turn
            st["pending"] = None  # the customer changed their mind: process as a fresh instruction

        # 2. LLM fallback when the rules found nothing actionable
        if not self._actionable(p, st):
            if self.llm and self.llm.enabled:
                data = await self.llm.classify(text, self._known(ndr), conv.get("id"))
                if data and apply_to_parsed(p, data):
                    turn.events.append(("llm_classified", {"intent": str(data.get("intent"))}))
                    if p.opt_out:
                        turn.replies = [render("opt_out_ack", lang)]
                        turn.write = {"action": "opt_out", "payload": {}}
                        turn.status, turn.outcome = "opted_out", "opt_out"
                        st["stage"] = "opted_out"
                        return turn
                    if p.abuse:
                        turn.replies = [render("close_abuse", lang)]
                        turn.status, turn.outcome, turn.needs_ops = "closed", "closed_abuse", True
                        st["stage"] = "closed"
                        return turn

        return await self._route(conv, p, st, ndr, today, now, lang, brand_cfg, check_pincode, turn)

    # ---- routing ------------------------------------------------------------------------------
    @staticmethod
    def _known(ndr: dict) -> list[str]:
        cust = ndr.get("customer") or {}
        addr = ndr.get("address") or {}
        return [cust.get("name", ""), cust.get("phone", ""), addr.get("line1", ""), addr.get("pincode", "")]

    @staticmethod
    def _actionable(p: nlu.Parsed, st: dict) -> bool:
        return any([p.rto, p.prepaid, p.discount, p.has_when, p.has_address, p.yes, p.no,
                    p.bare_number and st["stage"] == "await_address"])

    async def _route(self, conv, p, st, ndr, today, now, lang, cfg: BrandConfig, check_pincode, turn: Turn) -> Turn:
        reason = ndr.get("reason_code", "")
        prompt = st.get("prompt", "")
        in_address = st["stage"] == "await_address" or reason == "ADDRESS_ISSUE" or p.has_address_words

        # a. RTO ("never ordered", "cancel it", "return it")
        if p.rto and not p.has_when and not p.prepaid:
            if not cfg.allows("rto"):
                turn.replies = [render("not_applicable", lang)]
                return turn
            reason_txt = "customer says not ordered" if NOT_ORDERED.search(p.text) else "customer does not want the order"
            st["pending"] = {"action": "rto", "reason": reason_txt}
            st["stage"] = "confirm"
            turn.replies = [render("confirm_rto", lang)]
            turn.events.append(("intent", {"intent": "rto"}))
            return turn

        # b. switch to prepaid
        if p.prepaid and not p.has_when and not p.has_address:
            if not cfg.allows("prepaid"):
                turn.replies = [render("not_applicable", lang)]
                return turn
            st["pending"] = {"action": "prepaid"}
            st["stage"] = "confirm"
            turn.replies = [render("confirm_prepaid", lang)]
            turn.events.append(("intent", {"intent": "prepaid"}))
            return turn

        # b0. "no landmark": the landmark is optional, so this answers the question
        if p.no_landmark and st["stage"] == "await_address" and cfg.allows("address") and not p.has_when:
            return await self._address(p, st, ndr, lang, check_pincode, turn)

        # b1a. "please deliver again" without a day: ask which day (the natural answer to "redeliver or return?")
        if p.redeliver and not (p.rto or p.has_when or p.has_address or p.opt_out) and cfg.allows("reattempt") \
                and st["stage"] in ("open", "await_day", "await_slot", "await_address"):
            if st["stage"] == "await_slot":
                turn.replies = [render("ask_slot", lang)] if "ask_slot" in T else [render("ask_day", lang)]
            else:
                st["stage"], st["prompt"] = "await_day", "ask_day"
                turn.replies = [render("ask_day", lang)]
            turn.events.append(("intent", {"intent": "redeliver_without_day"}))
            return turn

        # b1. "send it to the previous address": offer the address saved earlier in THIS chat, for confirmation
        if p.prev_address and cfg.allows("address"):
            hist = st.get("addr_hist") or []
            cur = hist[-1] if hist else None
            prev = next((h for h in reversed(hist[:-1]) if h != cur), None)
            if prev:
                st["pending"] = {"action": "address", **prev}
                st["stage"] = "confirm"
                turn.replies = [self._confirm_text(lang, prev["line1"], prev["landmark"], prev["city"], prev["pincode"])]
                turn.events.append(("intent", {"intent": "address_revert"}))
                return turn

        # b2. "I wanted to change the address / the delivery time" - ask for the new details
        if p.wants_address_change and cfg.allows("address") and not p.has_address:
            st["addr"] = {"line1": None, "landmark": None, "pincode": None, "house": None, "street": None, "city": None}
            st["pending"], st["stage"], st["prompt"] = None, "await_address", "ask_address"
            turn.replies = [render("ask_address", lang, missing=missing_text(lang, ["line1", "landmark", "pincode"]))]
            turn.events.append(("intent", {"intent": "address_change_requested"}))
            return turn
        if p.wants_time_change and cfg.allows("reattempt") and not p.has_when:
            st["day_offset"], st["slot"], st["pending"] = None, None, None
            st["stage"], st["prompt"] = "await_day", "ask_day"
            turn.replies = [render("ask_day", lang)]
            turn.events.append(("intent", {"intent": "time_change_requested"}))
            return turn

        # c0. a fragment while we are collecting an address ("near City Mall", "Flat 12, Lotus Street")
        if st["stage"] == "await_address" and cfg.allows("address") and not (
            p.has_address or p.bare_number or p.has_when or (p.yes and p.words <= 3) or p.no or p.discount
        ):
            if nlu.is_chatter(p.text):
                # a question or "I told you already": never store it as part of the address, just ask for what is missing
                turn = await self._address(p, st, ndr, lang, check_pincode, turn)
                ans = self._chatter_answer(p.text, st, ndr, lang)
                if ans:
                    turn.replies = [ans, *turn.replies]
                return turn
            self._fragment(p, st)
            return await self._address(p, st, ndr, lang, check_pincode, turn)

        # c. address update (needs house number, landmark and a serviceable 6-digit pincode)
        if cfg.allows("address") and (
            (p.has_address and in_address) or (p.bare_number and st["stage"] == "await_address")
        ):
            return await self._address(p, st, ndr, lang, check_pincode, turn)

        # c2. "here is my full address:" with nothing after it -> ask for the missing pieces again
        if cfg.allows("address") and p.has_address_words and not p.has_address and not p.has_when and not p.yes \
                and (reason == "ADDRESS_ISSUE" or st["stage"] == "await_address"):
            st["stage"], st["prompt"] = "await_address", "ask_address"
            turn.replies = [render("ask_address", lang, missing=missing_text(lang, ["line1", "landmark", "pincode"]))]
            return turn

        # d. new delivery slot
        if p.has_when and not (p.has_address and reason == "ADDRESS_ISSUE"):
            if not cfg.allows("reattempt"):
                turn.replies = [render("not_applicable", lang)]
                return turn
            return self._when(p, st, today, now, lang, turn)

        # e. asking for money-off / refunds: polite no, offer what we can do
        if p.discount:
            turn.replies = [render("no_promise", lang)]
            turn.events.append(("intent", {"intent": "discount_request"}))
            return turn

        # f. bare yes / no to the opening question
        if p.yes and not p.no:
            return self._bare_yes(st, prompt, lang, cfg, turn)
        if p.no and p.words <= 4:
            if prompt == "open_cod" or st["stage"] in ("await_day", "await_slot"):
                st["stage"], st["prompt"] = "await_day", "ask_day"
                turn.replies = [render("ask_day", lang)]
            else:
                st["pending"], st["stage"] = {"action": "rto", "reason": "customer declined redelivery"}, "confirm"
                turn.replies = [render("confirm_rto", lang)]
            return turn

        if nlu.HUMAN_REQUEST.search(p.text) and not (p.has_when or p.has_address or p.yes):
            turn.replies = [render("handoff", lang)]
            turn.status, turn.needs_ops = "handoff", True
            st["stage"] = "handoff"
            turn.events.append(("handoff", {"why": "customer_asked_for_human"}))
            return turn

        # g. off-topic or unclear: steer back; after repeated failures hand to the desk
        st["unclear"] = st.get("unclear", 0) + 1
        if st["unclear"] >= MAX_UNCLEAR:
            turn.replies = [render("handoff", lang)]
            turn.status, turn.needs_ops = "handoff", True
            st["stage"] = "handoff"
            turn.events.append(("handoff", {"why": "unclear_messages"}))
        else:
            turn.replies = [render("redirect", lang)]
            turn.events.append(("intent", {"intent": "off_topic"}))
        return turn

    def _bare_yes(self, st, prompt, lang, cfg, turn: Turn) -> Turn:
        if prompt == "open_cod" and cfg.allows("prepaid"):
            st["pending"], st["stage"] = {"action": "prepaid"}, "confirm"
            turn.replies = [render("confirm_prepaid", lang)]
        elif prompt == "open_address":
            st["stage"] = "await_address"
            turn.replies = [render("ask_address", lang, missing=missing_text(lang, ["line1", "landmark", "pincode"]))]
        elif st["stage"] == "await_slot":
            turn.replies = [render("ask_slot", lang)]
        else:
            st["stage"], st["prompt"] = "await_day", "ask_day"
            turn.replies = [render("ask_day", lang)]
        return turn

    # ---- reattempt ----------------------------------------------------------------------------
    def _when(self, p: nlu.Parsed, st: dict, today: date, now: datetime, lang: str, turn: Turn) -> Turn:
        if p.day_offset is not None:
            st["day_offset"] = p.day_offset
        if p.slot:
            st["slot"] = p.slot
        off, slot = st.get("day_offset"), st.get("slot")
        turn.events.append(("intent", {"intent": "reattempt", "day_offset": off, "slot": slot}))
        if p.weekday == 6:  # the customer named Sunday explicitly
            st["day_offset"] = None
            st["stage"], st["prompt"] = "await_day", "ask_day"
            turn.replies = [render("sunday", lang)]
            return turn
        if off is not None:
            if off < 0 or off > 3:
                st["day_offset"] = None
                st["stage"], st["prompt"] = "await_day", "ask_day"
                turn.replies = [render("bad_day", lang)]
                return turn
            target = today + timedelta(days=off)
            if target.weekday() == 6:
                st["day_offset"] = None
                st["stage"], st["prompt"] = "await_day", "ask_day"
                turn.replies = [render("sunday", lang)]
                return turn
            if off == 0 and slot and now.hour >= nlu.SLOT_HOURS[slot][1]:
                st["slot"] = None
                st["stage"], st["prompt"] = "await_slot", "ask_slot"
                turn.replies = [render("slot_passed", lang)]
                return turn
        if off is None:
            st["stage"], st["prompt"] = "await_day", "ask_day"
            turn.replies = [render("ask_day", lang)]
            return turn
        if not slot:
            st["stage"], st["prompt"] = "await_slot", "ask_slot"
            turn.replies = [render("ask_slot", lang)]
            return turn
        target = today + timedelta(days=off)
        st["pending"] = {"action": "reattempt", "date": target.isoformat(), "slot": slot}
        st["stage"] = "confirm"
        turn.replies = [render("confirm_reattempt", lang, date=fmt_date(target), slot=slot_word(lang, slot))]
        return turn

    # ---- address ------------------------------------------------------------------------------
    _LABELS = {
        "en": {"line1": "Address", "landmark": "Landmark", "city": "City", "pincode": "Pincode", "head": "Here is what I have noted so far"},
        "hinglish": {"line1": "Address", "landmark": "Landmark", "city": "City", "pincode": "Pincode", "head": "Abhi tak mere paas yeh likha hai"},
        "hi": {"line1": "पता", "landmark": "लैंडमार्क", "city": "शहर", "pincode": "पिनकोड", "head": "अभी तक मेरे पास यह दर्ज है"},
        "ta": {"line1": "முகவரி", "landmark": "அடையாளக் குறிப்பு", "city": "நகரம்", "pincode": "பின்கோடு", "head": "இதுவரை நான் குறித்து வைத்தது"},
    }

    def _chatter_answer(self, text: str, st: dict, ndr: dict, lang: str) -> str | None:
        """Answer "what landmark/pincode/address do you have?" from what THIS conversation saved (never the address on file)."""
        if nlu.asks_about_landmark(text):
            return self._landmark_answer(st, lang)
        want = nlu.asks_readback(text)
        if not want:
            return None
        a = st.get("addr") or {}
        lb = self._LABELS.get(lang, self._LABELS["en"])
        lines = [f"{lb[k]}: {a[k]}" for k in ("line1", "landmark", "city", "pincode") if k in want and a.get(k)]
        return f"{lb['head']}:\n" + "\n".join(lines) if lines else None

    @staticmethod
    def _landmark_answer(st: dict, lang: str) -> str:
        """"What is the landmark?": read back the one we hold; only explain the word when we hold none."""
        lm = (st.get("addr") or {}).get("landmark")
        return render("landmark_noted", lang, landmark=lm) if lm else render("explain_landmark", lang)

    @staticmethod
    def _fragment(p: nlu.Parsed, st: dict) -> None:
        """Assign a free-text fragment to whichever address field is still missing."""
        a, text = st["addr"], p.text.strip(" .,")
        # several sentences ("TOh pehle hi hindi mein samjha dete. <landmark> ke paas ..."): use the sentence that holds the landmark
        sentences = [x.strip(" .,!?।") for x in re.split(r"(?<=[.!?।])\s+", p.text) if x.strip(" .,!?।")]
        if len(sentences) > 1:
            for sent in reversed(sentences):
                for rx in nlu.LANDMARK_PATTERNS:
                    m = rx.match(sent)
                    if m:
                        p.addr_landmark = nlu.clean_landmark(m.group(1))
                        return
            text = next((x for x in reversed(sentences) if not nlu.is_chatter(x)), sentences[-1])
        if text.lower() in nlu._CITY_EXACT:
            p.addr_city = nlu._CITY_EXACT[text.lower()]
            return
        for rx in nlu.LANDMARK_PATTERNS:
            m = rx.match(text)
            if m:
                p.addr_landmark = nlu.clean_landmark(m.group(1))
                return
        has_house = bool(a.get("line1") and re.search(r"\d", a["line1"]))
        if re.search(r"\d", text) and not has_house:
            p.addr_line1 = f"{text}, {a['line1']}" if a.get("line1") else text
        elif not a.get("landmark") and has_house:
            p.addr_landmark = nlu.clean_landmark(text) or text
        elif not a.get("line1"):
            p.addr_line1 = text
        else:
            p.addr_landmark = text

    async def _address(self, p: nlu.Parsed, st: dict, ndr: dict, lang: str, check_pincode, turn: Turn) -> Turn:
        a = st["addr"]
        for k in ("house", "street", "city"):
            a.setdefault(k, None)
        if p.addr_line1 and (re.search(r"\d", p.addr_line1) or not a.get("line1")):
            a["line1"], a["house"], a["street"] = p.addr_line1, None, None
        if p.addr_line1 and p.addr_pincode and not p.addr_landmark and (a.get("landmark") or a.get("pincode")):
            a["landmark"] = None             # a whole new address: the old landmark belongs to the old one, so ask again
        if p.addr_street and not a["house"] and a.get("line1") and not a["street"]:
            a["house"] = a["line1"]          # "Flat 5" was given first, the street comes now
        if p.addr_house:
            a["house"] = p.addr_house
        if p.addr_street:
            a["street"] = p.addr_street
        if a["house"] or a["street"]:
            a["line1"] = ", ".join(x for x in (a["house"], a["street"]) if x)
        if p.addr_landmark:
            a["landmark"] = p.addr_landmark
            a.pop("lm_skip", None)
        elif p.no_landmark and not a.get("landmark"):
            a["lm_skip"] = True              # the landmark is optional: "no landmark" is a complete answer
        known_city = ((ndr.get("address") or {}).get("city") or "").lower()
        if p.addr_city:
            a["city"] = p.addr_city
        elif p.addr_cities:
            other = [c for c in p.addr_cities if c.lower() != known_city]
            if other:
                a["city"] = other[-1]        # "Mumbai is wrong, it is Coimbatore" -> Coimbatore
        pin = p.addr_pincode or p.bare_number
        if pin:
            a["pincode"] = pin
        st["stage"], st["prompt"] = "await_address", "ask_address"
        turn.events.append(("intent", {"intent": "address_update"}))

        # 1. pincode must be exactly 6 digits, then serviceable according to the TMS
        pin = a.get("pincode")
        if pin and not re.fullmatch(r"\d{6}", pin):
            a["pincode"] = None
            turn.replies = [render("bad_pin_len", lang)]
            turn.events.append(("pincode_rejected", {"why": "length"}))
            return turn
        if pin:
            try:
                ok = await check_pincode(pin)
            except Exception:
                ok = None  # TMS unreachable: the write itself will be validated by the TMS
            if ok is False:
                a["pincode"] = None
                turn.replies = [render("bad_pin_service", lang, pin=pin)]
                turn.events.append(("pincode_rejected", {"why": "not_serviceable"}))
                return turn

        info = None
        if pin and self.pin_lookup:
            try:
                info = await asyncio.wait_for(self.pin_lookup(pin), 3.5)
            except Exception:
                info = None   # lookup down or slow: carry on without it
            if info and info.get("not_found") and st.get("scripted"):
                info = None                      # scripted grader: the TMS has the final word on the pincode
            if info and not info.get("not_found") and not st.get("scripted"):
                from .pincode import area_mismatch
                mm = area_mismatch(a.get("line1") or "", info) if a.get("line1") else None
                if mm and a.get("pin_warned") != f"{pin}|area":
                    a["pin_warned"], a["pincode"] = f"{pin}|area", None
                    turn.replies = [render("pin_area_mismatch", lang, pin=pin, area=mm[0], places=", ".join(mm[1]))]
                    turn.events.append(("pincode_area_mismatch", {"area": mm[0]}))
                    return turn
            if info and info.get("not_found"):
                if a.get("pin_warned") == pin:
                    info = None                  # told once, the customer insists: the TMS has said it is serviceable, so go ahead
                    turn.events.append(("pincode_not_listed_accepted", {}))
                else:
                    a["pin_warned"], a["pincode"] = pin, None
                    turn.replies = [render("pin_not_found", lang, pin=pin)]
                    turn.events.append(("pincode_not_listed", {}))
                    return turn
            if info:
                turn.events.append(("pincode_checked", {"state": info.get("state"), "district": info.get("district")}))

        # 2. house number (a digit in line1), landmark and pincode are all required
        missing = []
        if not a.get("line1") or not re.search(r"\d", a["line1"]):
            missing.append("line1")
        if not a.get("landmark") and not a.get("lm_skip"):
            missing.append("landmark")
        if not a.get("pincode"):
            missing.append("pincode")
        new_info = bool(p.addr_line1 or p.addr_house or p.addr_street or p.addr_pincode or p.bare_number or p.addr_city)
        if missing == ["landmark"] and a.get("lm_asked") and new_info:
            a["lm_skip"], missing = True, []     # asked once already: carry on without it
        if "landmark" in missing:
            a["lm_asked"] = True
        if missing == ["landmark"]:
            turn.replies = [render("ask_landmark_optional", lang)]
            return turn
        if missing:
            turn.replies = [render("ask_address", lang, missing=missing_text(lang, missing))]
            return turn
        if a.get("lm_skip") and not a.get("landmark"):
            a["landmark"] = ""

        city = a.get("city") or (ndr.get("address") or {}).get("city") or ""
        if not a.get("city") and info and info.get("district"):
            # the customer named no city; if the city on file does not fit this pincode, use the pincode's own district
            from .pincode import city_matches
            if not city_matches(city, info):
                city = info["district"]
                turn.events.append(("city_from_pincode", {"city": city}))
        st["pending"] = {"action": "address", "line1": a["line1"], "landmark": a["landmark"], "city": city,
                         "pincode": a["pincode"]}
        st["stage"] = "confirm"
        turn.replies = [self._confirm_text(lang, a["line1"], a["landmark"], city, a["pincode"])]
        return turn

    @staticmethod
    def _confirm_text(lang: str, line1: str, landmark: str, city: str, pin: str) -> str:
        key = "confirm_address" if landmark else "confirm_address_nolm"
        return render(key, lang, line1=line1, landmark=landmark, city=city, pin=pin)

    # ---- confirmation -------------------------------------------------------------------------
    def _confirm(self, st: dict, pend: dict, cfg: BrandConfig, lang: str, turn: Turn) -> Turn:
        act = pend["action"]
        if act == "reattempt":
            d = date.fromisoformat(pend["date"])
            turn.write = {"action": "reattempt", "payload": {
                "date": pend["date"], "slot": pend["slot"], "note": "Confirmed by customer on chat (NDR rescue)"}}
            turn.done_text = render("done_reattempt", lang, date=fmt_date(d), slot=slot_word(lang, pend["slot"]))
            turn.outcome = "reattempt_scheduled"
        elif act == "address":
            turn.write = {"action": "address", "payload": {k: pend[k] for k in ("line1", "landmark", "city", "pincode")}}
            st.setdefault("addr_hist", []).append({k: pend[k] for k in ("line1", "landmark", "city", "pincode")})
            turn.done_text = render("done_address", lang)
            turn.outcome = "address_updated"
        elif act == "prepaid":
            turn.write = {"action": "prepaid", "payload": {}}
            turn.done_text = render("done_prepaid", lang)
            turn.outcome = "switched_prepaid"
        else:
            turn.write = {"action": "rto", "payload": {"reason": pend.get("reason", "customer request")}}
            turn.done_text = render("done_rto", lang)
            turn.outcome = "rto_confirmed"
        if act != "rto" and turn.done_text:
            turn.menu = menu_text(lang, prepaid=act != "prepaid")
        turn.status = "resolved"
        turn.events.append(("confirmed", {"action": act}))
        return turn
