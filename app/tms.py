"""TMS client: retries with backoff, rate limiting, pagination and idempotent writes.

Rules that matter (from the kick-off call):
* 30 requests/minute per key (429 + Retry-After). We stay under it with a sliding-window limiter and
  honour Retry-After if we still get a 429.
* The service is flaky: 5xx and timeouts are retried with exponential backoff and jitter.
* A write is only retried after an ambiguous failure (5xx / timeout) if it carries an Idempotency-Key,
  because otherwise a retry could double-book a courier. Same key on every retry, so the TMS dedupes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import deque
from typing import Any, AsyncIterator, Awaitable, Callable

import httpx

log = logging.getLogger("app.tms")


class TmsError(Exception):
    def __init__(self, status: int, body: Any = None, message: str = ""):
        super().__init__(message or f"TMS error {status}")
        self.status = status
        self.body = body


class TmsUnavailable(TmsError):
    """Retries exhausted; the outcome of a write may be unknown."""

    def __init__(self, message: str = "TMS unavailable after retries", last_status: int = 0):
        super().__init__(last_status, None, message)


class RateLimiter:
    """Sliding window: at most `per_min` calls in any 60 s. Also honours a server-requested pause."""

    def __init__(
        self,
        per_min: int = 28,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self.per_min = per_min
        self.clock = clock
        self.sleep = sleep
        self.calls: deque[float] = deque()
        self.blocked_until = 0.0
        self._lock: asyncio.Lock | None = None

    def block_for(self, seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, self.clock() + max(0.0, seconds))

    async def acquire(self) -> None:
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            while True:
                now = self.clock()
                if now < self.blocked_until:
                    await self.sleep(self.blocked_until - now)
                    continue
                while self.calls and now - self.calls[0] >= 60:
                    self.calls.popleft()
                if len(self.calls) < self.per_min:
                    self.calls.append(now)
                    return
                await self.sleep(60 - (now - self.calls[0]) + 0.01)


def extract_items(data: Any) -> list[dict]:
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        for key in ("items", "data", "results", "ndrs", "events", "ndr"):
            v = data.get(key)
            if isinstance(v, list):
                return [d for d in v if isinstance(d, dict)]
        if "awb" in data:
            return [data]
    return []


def _next_page(data: Any) -> int | None:
    if not isinstance(data, dict):
        return None
    nxt = data.get("next_page")
    if nxt is None and isinstance(data.get("pagination"), dict):
        nxt = data["pagination"].get("next_page")
    if isinstance(nxt, bool) or nxt in (None, "", 0):
        return None
    try:
        return int(nxt)
    except (TypeError, ValueError):
        return None


def _retry_after(resp: httpx.Response, default: float = 2.0) -> float:
    try:
        return max(0.0, float(resp.headers.get("Retry-After", default)))
    except ValueError:
        return default


def _serviceable(data: Any) -> bool:
    if isinstance(data, bool):
        return data
    if isinstance(data, dict):
        for k in ("serviceable", "is_serviceable", "deliverable", "valid", "available", "ok"):
            if k in data:
                v = data[k]
                return v if isinstance(v, bool) else str(v).strip().lower() in ("true", "yes", "1", "serviceable")
        if "status" in data:
            return str(data["status"]).strip().lower() in ("serviceable", "ok", "active", "available")
        return True  # 200 with no recognised flag: treat as serviceable (a 404/4xx means no)
    return bool(data)


class TmsClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        http: httpx.AsyncClient | None = None,
        limiter: RateLimiter | None = None,
        max_retries: int = 5,
        timeout: float = 15.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        backoff_base: float = 0.5,
        backoff_cap: float = 8.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.http = http or httpx.AsyncClient()
        self.limiter = limiter or RateLimiter()
        self.max_retries = max_retries
        self.timeout = timeout
        self.sleep = sleep
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.request_count = 0

    async def _backoff(self, attempt: int) -> None:
        delay = min(self.backoff_cap, self.backoff_base * (2**attempt))
        await self.sleep(delay * (0.5 + random.random() / 2))

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        json_body: dict | None = None,
        idem_key: str | None = None,
    ) -> Any:
        is_write = method.upper() != "GET"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        # A write with no idempotency key must never be retried after an ambiguous failure.
        retry_ambiguous = (not is_write) or bool(idem_key)
        last_status = 0
        for attempt in range(self.max_retries + 1):
            await self.limiter.acquire()
            self.request_count += 1
            try:
                resp = await self.http.request(
                    method, self.base_url + path, params=params, json=json_body,
                    headers=headers, timeout=self.timeout,
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                log.warning("tms %s %s transport error: %s", method, path, type(exc).__name__)
                if not retry_ambiguous:
                    raise TmsUnavailable("transport error on a write with no idempotency key") from exc
                last_status = 0
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                continue
            last_status = resp.status_code
            if resp.status_code == 429:
                wait = _retry_after(resp)
                log.warning("tms 429, waiting %.1fs", wait)
                self.limiter.block_for(wait)
                continue  # rejected before processing: safe to retry even without a key
            if resp.status_code >= 500:
                log.warning("tms %s %s -> %s", method, path, resp.status_code)
                if not retry_ambiguous:
                    raise TmsUnavailable("5xx on a write with no idempotency key", resp.status_code)
                if attempt < self.max_retries:
                    await self._backoff(attempt)
                continue
            if resp.status_code >= 400:
                try:
                    body = resp.json()
                except ValueError:
                    body = resp.text[:300]
                raise TmsError(resp.status_code, body)
            if not resp.content:
                return {}
            try:
                return resp.json()
            except ValueError:
                return {"raw": resp.text[:300]}
        raise TmsUnavailable(f"{method} {path} failed after {self.max_retries + 1} attempts", last_status)

    # ---- reads -------------------------------------------------------------------------------
    async def iter_ndr(self, status: str = "open", per_page: int = 50, max_pages: int = 500) -> AsyncIterator[dict]:
        page: int | None = 1
        pages = 0
        while page and pages < max_pages:
            data = await self.request("GET", "/v1/ndr", params={"status": status, "page": page, "per_page": per_page})
            for item in extract_items(data):
                yield item
            nxt = _next_page(data)
            page = nxt if nxt and nxt != page else None
            pages += 1

    async def get_ndr(self, awb: str) -> dict | None:
        data = await self.request("GET", "/v1/ndr", params={"awb": awb})
        items = extract_items(data)
        for it in items:
            if it.get("awb") == awb:
                return it
        return items[0] if items else None

    async def get_shipment(self, awb: str) -> dict:
        data = await self.request("GET", f"/v1/shipments/{awb}")
        return data if isinstance(data, dict) else {"raw": data}

    async def pincode_serviceable(self, pincode: str) -> bool:
        try:
            data = await self.request("GET", f"/v1/pincodes/{pincode}")
        except TmsError as exc:
            if exc.status in (400, 404, 422):
                return False
            raise
        return _serviceable(data)

    # ---- writes (always pass an idempotency key) --------------------------------------------
    async def reattempt(self, awb: str, date: str, slot: str, note: str, idem_key: str) -> Any:
        return await self.request("POST", f"/v1/shipments/{awb}/reattempt",
                                  json_body={"date": date, "slot": slot, "note": note}, idem_key=idem_key)

    async def update_address(self, awb: str, line1: str, landmark: str, city: str, pincode: str, idem_key: str) -> Any:
        return await self.request("POST", f"/v1/shipments/{awb}/address",
                                  json_body={"line1": line1, "landmark": landmark, "city": city, "pincode": pincode},
                                  idem_key=idem_key)

    async def set_prepaid(self, awb: str, idem_key: str) -> Any:
        return await self.request("POST", f"/v1/shipments/{awb}/payment-mode",
                                  json_body={"mode": "prepaid"}, idem_key=idem_key)

    async def rto(self, awb: str, reason: str, idem_key: str) -> Any:
        return await self.request("POST", f"/v1/shipments/{awb}/rto", json_body={"reason": reason}, idem_key=idem_key)

    async def opt_out(self, awb: str, idem_key: str) -> Any:
        return await self.request("POST", f"/v1/shipments/{awb}/opt-out", json_body={}, idem_key=idem_key)

    async def aclose(self) -> None:
        await self.http.aclose()


class TmsRegistry:
    """One client (and one rate limiter) per API key, sharing a single HTTP connection pool."""

    def __init__(self, base_url: str, per_min: int = 28, http: httpx.AsyncClient | None = None):
        self.base_url = base_url
        self.per_min = per_min
        self.http = http or httpx.AsyncClient()
        self._clients: dict[str, TmsClient] = {}

    def get(self, api_key: str) -> TmsClient:
        if api_key not in self._clients:
            self._clients[api_key] = TmsClient(
                self.base_url, api_key, http=self.http, limiter=RateLimiter(self.per_min)
            )
        return self._clients[api_key]
