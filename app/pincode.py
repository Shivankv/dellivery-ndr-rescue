"""Optional pincode -> (state, district) lookup, used only to avoid writing a WRONG city to the TMS.

Safety rules: only the 6-digit pincode leaves the app (no customer data); short timeout; fail open (None) so the
conversation never depends on this service; definite answers are cached. A pincode the directory does not list (`{"not_found": True}`) is a warning, never a block.
Default source: the free India Post data behind https://api.postalpincode.in/pincode/<pin> (override with PINCODE_LOOKUP_URL).
"""
from __future__ import annotations

import logging
import re

import httpx

log = logging.getLogger("pincode")


def _office_names(offices: list[dict]) -> list[str]:
    """Post-office names without the type suffix or the bracketed note: "Ashoknagar (Bangalore)" -> "Ashoknagar"."""
    out: list[str] = []
    for o in offices:
        n = re.sub(r"\s*\([^)]*\)", "", o.get("Name") or "")
        n = re.sub(r"(?i)\s*\b[SBH]\.?O\b.*$", "", n).strip()
        if n and n not in out:
            out.append(n)
    return sorted(out)


class PincodeLookup:
    def __init__(self, base_url: str = "https://api.postalpincode.in/pincode", timeout: float = 2.5, client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client = client
        self._cache: dict[str, dict] = {}

    async def info(self, pin: str) -> dict | None:
        if not re.fullmatch(r"\d{6}", pin or ""):
            return None
        if pin in self._cache:
            return self._cache[pin]
        try:
            client = self._client or httpx.AsyncClient(timeout=self.timeout)
            try:
                r = await client.get(f"{self.base_url}/{pin}", timeout=self.timeout)
            finally:
                if self._client is None:
                    await client.aclose()
            if r.status_code != 200:
                return None
            data = r.json()
            first = data[0] if isinstance(data, list) and data else data
            offices = (first or {}).get("PostOffice") or []
            if not offices:
                if isinstance(first, dict) and str(first.get("Status", "")).lower() in ("error", "404") and "PostOffice" in first:
                    out = {"not_found": True}      # a definite answer: the directory has no such pincode
                    self._cache[pin] = out
                    return out
                return None
            out = {
                "state": (offices[0].get("State") or "").strip() or None,
                "district": (offices[0].get("District") or "").strip() or None,
                "places": _office_names(offices),      # the "Office Name" column only
                "blocks": sorted({(o.get("Block") or "").strip() for o in offices if o.get("Block")}),
            }
            self._cache[pin] = out
            return out
        except Exception as exc:  # network down, bad JSON, timeout: never block the conversation
            log.info("pincode lookup unavailable: %s", type(exc).__name__)
            return None


def city_matches(city: str, info: dict) -> bool:
    """Is the city we already hold plausibly the place this pincode belongs to?"""
    c = (city or "").strip().lower()
    if not c:
        return False
    names = [info.get("district") or ""] + list(info.get("places") or []) + list(info.get("blocks") or [])
    return any(c in n.lower() or n.lower() in c for n in names if n)


_AREA_WORDS = r"layout|nagar|colony|extension|extn|stage|sector|phase|town|enclave|vihar|puram|halli|palya|pura|pet|peth|wadi"
_NOT_AREA = re.compile(r"(?i)^(?:flat|house|door|plot|no\b|#|\d|near|nearby|opp|opposite|behind|beside|next|close)|\b(?:road|rd|main|cross|street|st|lane|gate|apartments?|residency|villa|tower|towers|building)\b")
_NOISE = re.compile(r"(?i)\b(?:\d+(?:st|nd|rd|th)|i{1,3}|iv|v|" + _AREA_WORDS + r")\b|\d+")


def area_candidates(line1: str) -> list[tuple[str, str]]:
    """(shown name, core name) for each part of the address that looks like a locality: "HSR Layout" -> ("HSR Layout", "hsr")."""
    out = []
    for part in (line1 or "").split(","):
        part = part.strip()
        if not part or _NOT_AREA.search(part) or not re.search(rf"(?i)\b(?:{_AREA_WORDS})\b", part):
            continue
        core = re.sub(r"\s+", " ", _NOISE.sub(" ", part)).strip().lower()
        if len(core) >= 3:
            out.append((part, core))
    return out


def area_mismatch(line1: str, info: dict) -> tuple[str, list[str]] | None:
    """(the locality the customer wrote, the post offices of the pincode) when NONE of the address's localities is one of them.
    Only the post-office names (the "Office Name" column) are compared - never the district or block, which cover many areas."""
    cands = area_candidates(line1)
    places = [re.sub(r"(?i)\s*\b[SBH]\.?O\b.*$", "", re.sub(r"\s*\([^)]*\)", "", n)).strip() for n in (info.get("places") or [])]
    places = [n for n in dict.fromkeys(places) if n]
    if not cands or not places:
        return None                      # no office names for this pincode: nothing reliable to compare with
    low = [x.lower() for x in places]
    for _, core in cands:
        if any(core in h or (len(h) >= 4 and h in core) for h in low):
            return None
    return cands[0][0], places[:4]
