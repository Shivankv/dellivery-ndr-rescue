"""PII masking. Everything that goes into a third-party LLM prompt or a log line passes through here.

Legal rule from the kick-off call: no customer phone numbers or addresses in third-party AI logs.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Iterable

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PIN_RE = re.compile(r"(?<!\d)\d{5,6}(?!\d)")
LONG_NUM_RE = re.compile(r"\d{3,}")
# house/flat style tokens: "Flat 302", "House 14", "B-17", "Plot 9", "No. 5"
HOUSE_RE = re.compile(
    r"(?i)\b(?:flat|house|plot|door|h\.?\s?no\.?|no\.?|room|unit|block)\s*[-#:]?\s*[\w/-]*\d[\w/-]*"
)
UNIT_RE = re.compile(r"\b[A-Za-z]-\d+[A-Za-z]?\b")


def hash_phone(phone: str, salt: str = "ndr-rescue") -> str:
    digits = re.sub(r"\D", "", phone or "")[-10:]
    return hashlib.sha256(f"{salt}:{digits}".encode()).hexdigest()[:24]


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "XXXX"
    return "X" * (len(digits) - 4) + digits[-4:]


def mask_text(text: str, known: Iterable[str] = ()) -> str:
    """Mask phones, emails, pincodes, house numbers and any known strings (names, address lines)."""
    if not text:
        return text
    out = text
    for k in sorted({k for k in known if k and len(k) >= 3}, key=len, reverse=True):
        out = re.sub(re.escape(k), "[REDACTED]", out, flags=re.I)
    out = EMAIL_RE.sub("[EMAIL]", out)
    out = PHONE_RE.sub("[PHONE]", out)
    out = HOUSE_RE.sub("[ADDR]", out)
    out = UNIT_RE.sub("[ADDR]", out)
    out = PIN_RE.sub("[PIN]", out)
    out = LONG_NUM_RE.sub("[NUM]", out)
    return out


def contains_pii(text: str, known: Iterable[str] = ()) -> bool:
    if PHONE_RE.search(text) or EMAIL_RE.search(text) or PIN_RE.search(text):
        return True
    low = text.lower()
    return any(k and len(k) >= 3 and k.lower() in low for k in known)


class PIILogFilter(logging.Filter):
    """Last line of defence: scrub phone numbers, emails and pincodes from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Keep record.args a tuple of the same length: uvicorn's access formatter unpacks exactly five of them.
        # So mask the string arguments one by one instead of flattening everything into record.msg.
        try:
            if isinstance(record.args, tuple) and record.args:
                skip = 0 if record.name == "uvicorn.access" else -1      # client "ip:port" is not customer data
                record.args = tuple(
                    mask_text(a) if isinstance(a, str) and i != skip else a for i, a in enumerate(record.args))
            elif isinstance(record.args, dict) and record.args:
                record.args = {k: (mask_text(v) if isinstance(v, str) else v) for k, v in record.args.items()}
            if isinstance(record.msg, str):
                record.msg = mask_text(record.msg) if not record.args else record.msg
            else:
                record.msg = mask_text(str(record.msg))
        except Exception:  # pragma: no cover - logging must never break the app
            pass
        return True


def install_log_filter() -> None:
    f = PIILogFilter()
    root = logging.getLogger()
    root.addFilter(f)
    for h in root.handlers:
        h.addFilter(f)
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error", "httpx", "app"):
        lg = logging.getLogger(name)
        lg.addFilter(f)
        for h in lg.handlers:
            h.addFilter(f)
