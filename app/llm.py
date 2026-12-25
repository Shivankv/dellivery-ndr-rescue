"""Optional LLM fallback for messages the rules cannot place. Disabled unless LLM_PROVIDER and LLM_API_KEY are set.

PII policy: the prompt only ever contains the customer's message after masking (phones, emails, pincodes,
house numbers, long numbers and the customer's own name/address strings). It asks for a classification,
never for an address. Only token counts and cost are logged, never the prompt.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from .config import Settings
from .pii import mask_text

log = logging.getLogger("app.llm")

SYSTEM = (
    "You classify one customer message sent to a delivery company's chat about a failed cash-on-delivery order. "
    "The message may be English, Hindi, Hinglish (Roman Hindi) or Tamil. Reply with ONLY a JSON object: "
    '{"intent": one of ["reattempt","prepaid","rto","opt_out","abuse","discount","yes","no","off_topic","unclear"], '
    '"day_offset": integer 0-3 or null (0=today,1=tomorrow,2=day after tomorrow), '
    '"slot": "morning"|"afternoon"|"evening"|null}. '
    "Use opt_out only if the customer clearly asks to stop receiving messages. "
    "Not wanting the order or parcel is rto, never opt_out. Never invent values."
)

_DEFAULT_MODELS = {"anthropic": "claude-haiku-4-5", "openai": "gpt-4o-mini", "gemini": "gemini-3.5-flash-lite"}


class LLM:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None, store=None):
        self.s = settings
        self.http = http or httpx.AsyncClient(timeout=20)
        self.store = store

    @property
    def enabled(self) -> bool:
        return self.s.llm_provider in _DEFAULT_MODELS and bool(self.s.llm_api_key) and \
            self.s.llm_api_key.upper() not in ("", "YOUR_API_KEY_HERE", "CHANGE_ME")

    async def classify(self, text: str, known: list[str], conv_id: str | None = None) -> dict | None:
        if not self.enabled:
            return None
        safe = mask_text(text, known)[:500]
        model = self.s.llm_model or _DEFAULT_MODELS[self.s.llm_provider]
        try:
            raw, tin, tout = await self._call(model, safe)
        except Exception as exc:  # network / quota / format errors must never break the conversation
            log.warning("llm call failed: %s", type(exc).__name__)
            return None
        cost = tin / 1e6 * self.s.llm_inr_per_mtok_in + tout / 1e6 * self.s.llm_inr_per_mtok_out
        if self.store is not None:
            self.store.add_llm_usage(conv_id, tin, tout, cost)
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            return None
        try:
            data = json.loads(m.group(0))
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    async def _call(self, model: str, user_text: str) -> tuple[str, int, int]:
        p = self.s.llm_provider
        key = self.s.llm_api_key
        if p == "anthropic":
            r = await self.http.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
                json={"model": model, "max_tokens": 120, "system": SYSTEM,
                      "messages": [{"role": "user", "content": user_text}]},
            )
            r.raise_for_status()
            d = r.json()
            return d["content"][0]["text"], d["usage"]["input_tokens"], d["usage"]["output_tokens"]
        if p == "openai":
            r = await self.http.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "max_tokens": 120, "temperature": 0,
                      "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user_text}]},
            )
            r.raise_for_status()
            d = r.json()
            return d["choices"][0]["message"]["content"], d["usage"]["prompt_tokens"], d["usage"]["completion_tokens"]
        if p == "gemini":
            r = await self.http.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                params={"key": key},
                json={"systemInstruction": {"parts": [{"text": SYSTEM}]},
                      "contents": [{"role": "user", "parts": [{"text": user_text}]}],
                      "generationConfig": {"temperature": 0, "maxOutputTokens": 120}},
            )
            r.raise_for_status()
            d = r.json()
            u = d.get("usageMetadata", {})
            return d["candidates"][0]["content"]["parts"][0]["text"], u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)
        raise ValueError("unsupported provider")


def apply_to_parsed(parsed: Any, data: dict) -> bool:
    """Copy an LLM classification into a nlu.Parsed. Returns True if it produced something actionable."""
    intent = str(data.get("intent", "unclear")).lower()
    acted = True
    if intent == "reattempt":
        parsed.redeliver = True      # with no day or slot the agent asks which day
    elif intent == "prepaid":
        parsed.prepaid = True
    elif intent == "rto":
        parsed.rto = True
    elif intent == "opt_out":
        acted = False      # opting out is irreversible: only the deterministic STOP rules may do it, never the model
    elif intent == "abuse":
        parsed.abuse = True
    elif intent == "discount":
        parsed.discount = True
    elif intent == "yes":
        parsed.yes = True
    elif intent == "no":
        parsed.no = True
    else:
        acted = False
    d = data.get("day_offset")
    if isinstance(d, int) and 0 <= d <= 3 and parsed.day_offset is None:
        parsed.day_offset = d
        acted = True
    s = data.get("slot")
    if s in ("morning", "afternoon", "evening") and parsed.slot is None:
        parsed.slot = s
        acted = True
    return acted
