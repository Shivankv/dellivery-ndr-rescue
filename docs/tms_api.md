# Dellivery TMS API (sandbox), as published at https://d2fx6o52qv8n2b.cloudfront.net/

Auth: `Authorization: Bearer <key>`. Get a key: `POST /v1/sandbox/tenants {"name"}`.
Limits: 30 requests per minute per key (429 + Retry-After). The service is flaky; retry 5xx.

- `GET /v1/ndr?status=open|closed&page=1&per_page=50` NDR events, paginated (`next_page` null at the end); `?awb=` for one
- `GET /v1/shipments/{awb}` shipment, status and timeline
- `POST /v1/shipments/{awb}/reattempt {"date":"YYYY-MM-DD","slot":"morning|afternoon|evening","note"}`
- `POST /v1/shipments/{awb}/address {"line1","landmark","city","pincode"}`
- `POST /v1/shipments/{awb}/payment-mode {"mode":"prepaid"}`
- `POST /v1/shipments/{awb}/rto {"reason"}`
- `POST /v1/shipments/{awb}/opt-out {}`
- `GET /v1/pincodes/{pincode}` serviceability
- `POST /v1/webhooks {"url"}` receive ndr.created events
- `POST /v1/sandbox/ndr {"reason_code","language","customer_name"}` create a fresh NDR for testing

Writes accept an `Idempotency-Key` header. Re-attempt dates: today to 3 days ahead (IST), not Sunday.

## Observed response shapes (from scripts/probe_tms.py against the live sandbox, 22 Dec 2026)
* `POST /v1/sandbox/tenants` -> 201 `{tenant_id, api_key, ndr_events}` (the tenant is seeded with NDR events)
* `GET /v1/ndr` -> `{data:[event...], page, per_page, total, next_page}`; `next_page` is null on the last page. `?awb=` returns the one event, which also carries `status`.
* Event: `{ndr_id, awb, brand, reason_code, courier_remark, attempt_no, attempted_at, payment_mode, cod_amount, customer:{name,phone,preferred_language}, address:{line1,city,pincode}, items:[{sku,name,qty}]}`
* `GET /v1/shipments/{awb}` -> `{awb, brand, status, payment_mode, cod_amount, address, next_attempt:{date,slot}|null, opted_out, timeline:[{at,event,detail}]}`
* `GET /v1/pincodes/{pin}` -> 200 `{pincode, valid, serviceable}` (a 5-digit pin gives `valid:false, serviceable:false`; 999999 gives `valid:true, serviceable:false`)
* `POST /v1/sandbox/ndr` -> 201, returns the new event (top-level `awb`)
* Writes return 200 with the updated shipment state `{awb, status, next_attempt, address, payment_mode, payment_link, opted_out}`.
* Idempotency: two `reattempt` calls with the same `Idempotency-Key` produced a single booking (timeline had 2 entries after both calls, not 3).

## Verified end to end on the live sandbox (scripts/live_smoke.py, 22 Dec 2026)
| Our action | TMS result |
|---|---|
| `reattempt` | status `REATTEMPT_SCHEDULED`, `next_attempt:{date,slot}`, timeline event `REATTEMPT_SCHEDULED` with our note |
| `address` | `address` gets `line1`, `landmark`, `pincode`; timeline `ADDRESS_UPDATED` |
| `payment-mode` prepaid | `payment_mode: PREPAID_PENDING`, timeline `PAYMENT_LINK_SENT`, response/shipment carry `payment_link` (we show it in the chat) |
| `rto` | status `RTO_CONFIRMED`, timeline `RTO_CONFIRMED` with our reason |
| `opt-out` | `opted_out: true` (re-check: the read after the STOP scenario hit an `INTERNAL / Upstream timeout`, the sandbox is flaky on purpose) |
Errors come as `{"error":{"code","message"}}`, e.g. `INTERNAL` "Upstream timeout".
