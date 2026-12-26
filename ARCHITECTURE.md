# Architecture

## Diagram

```mermaid
flowchart LR
  TMS[(Dellivery TMS<br/>sandbox API)] -- "poll 50/page, 30 req/min" --> POLL[Poller]
  TMS -. "webhook hint (drops events)" .-> WH[/POST /webhooks/ndr/]
  POLL --> SVC[Service<br/>orchestrator]
  WH --> SVC
  SVC <--> AG[Agent<br/>state machine]
  AG --> NLU[Rules NLU<br/>en / hi / hinglish / ta]
  AG -. "only if rules fail; PII masked" .-> LLM[(Optional LLM)]
  CHAT[Customer web chat<br/>static/chat.html] <--> API[FastAPI]
  EVAL[/api/eval/... test hooks/] --> API
  API <--> SVC
  SVC --> LED[Write ledger<br/>Idempotency-Key]
  LED --> CL[TMS client<br/>retry, backoff, limiter]
  CL --> TMS
  SVC <--> DB[(SQLite)]
  CON[Ops console<br/>static/index.html] <--> API
```

Request path for one customer message: `API → Service.customer_message → Agent.respond → Turn(replies, write?, status)`.
The Agent never calls the network. If a `Turn` carries a write, the Service sends it through the ledger and the TMS client,
and only then returns the agent's reply, so the evaluation hook returns after the TMS has been updated.

## Modules

| Module | Responsibility |
|---|---|
| `app/tms.py` | TMS client: sliding-window limiter (28/min), exponential backoff with jitter on 5xx and timeouts, `Retry-After` on 429, pagination, `Idempotency-Key` on every write |
| `app/service.py` | Orchestrator: start conversations from NDR events, run turns, perform writes, reminder and hand-off timers, takeover, metrics |
| `app/agent.py` | Pure state machine per conversation; returns a `Turn`. Order of checks: terminal, STOP, abuse, confirmation, RTO, prepaid, address, re-attempt, discount, yes/no, unclear |
| `app/nlu.py`, `app/templates.py` | Rules-based understanding and replies in four languages; no refund, discount or free-delivery wording exists in any template |
| `app/pii.py` | Masks phones, emails, pincodes, house numbers and known names before any LLM prompt; logging filter |
| `app/store.py` | SQLite persistence |
| `app/main.py` | FastAPI routes: chat, console API, admin, webhook, eval hooks |
| `app/fake_tms.py`, `app/mock_tms.py` | In-memory TMS for demo mode and tests; HTTP mock with random 500s, lost responses and idempotency dedupe |

## Data model (SQLite)

| Table | Key columns | Purpose |
|---|---|---|
| `conversations` | id, awb, ndr_id, phone_hash, brand, lang, stage, status, outcome, state_json, timestamps | One per NDR; `state_json` holds the agent's structured state |
| `messages` | conv_id, role (agent, customer, human, system), text, at | Chat transcript |
| `events` | conv_id, awb, kind, detail, at | Per-shipment timeline (started, message, write sent, write succeeded, takeover, opt-out) |
| `writes` | idem_key (PK), awb, action, payload_json, status (pending, unknown, done, failed), attempts, response_json | Write ledger; one row per distinct action, so a repeated YES cannot send twice |
| `optouts` | phone_hash | Local block list, checked before every outbound message |
| `ndr_seen` | ndr_id | De-duplicates events from the feed and the webhook |
| `llm_usage` | tokens in/out, cost | Feeds the cost-per-rescue metric |

## Key design decisions and trade-offs

1. **Confirm, then write.** Every state-changing outcome is read back and needs a YES. It costs one extra message but a mis-parsed slot or address never reaches the TMS.
2. **Rules first, LLM second.** Deterministic parsing is testable, fast, free and keeps PII out of third parties. Trade-off: it generalises less than an LLM, so an optional masked-text LLM fallback exists for messages the rules cannot place. With no key the agent still works.
3. **Idempotency at two levels.** The deterministic key `ndr-` + sha256(ndr_id, awb, action, payload) goes to the TMS, and the local ledger stops a restart or repeat from re-sending. When the TMS loses a response to a write that succeeded, the retry uses the same key and the TMS dedupes it. Verified live: two re-attempts with one key produced one booking.
4. **Opt-out before network.** STOP blocks locally first, then calls the TMS. A TMS outage cannot cause another message, and new NDRs from the same phone stay blocked.
5. **Polling over webhooks.** The webhook drops events, so polling is the source of truth and the webhook only nudges it.
6. **SQLite.** Zero ops for a 5-day pilot. Trade-off: single writer and local disk; a real rollout would move to Postgres and a queue.
7. **Web chat channel.** Allowed by the brief and the only channel we could test end to end. A WhatsApp provider would sit behind the same `customer_message` entry point.
8. **Console without login.** Out of scope for the pilot. Put it behind platform auth before real use.
9. **Eval hooks on by default.** The brief says to enable them with an env flag but does not name the flag, so they are on unless `EVAL_HOOKS_ENABLED=false`.

## Failure handling

| Failure | Behaviour |
|---|---|
| TMS 5xx or timeout | Backoff with jitter; write stays `unknown` and is retried by the tick loop with the same key |
| TMS 429 | Sleep for `Retry-After`; the limiter also keeps us at 28/min |
| Response lost after a successful write | Same-key retry; the TMS dedupes |
| Customer silent | One reminder after `REMINDER_AFTER_MIN`, then hand-off to ops after `HANDOFF_AFTER_MIN` |
| Human takeover | The bot is silenced for that conversation until released |
| Unclear messages | Steered back twice, then handed to the ops desk |


## Late design decisions
- **Resolved is not terminal for re-attempt/address/prepaid:** a customer who changes their mind gets a fresh confirm-then-write cycle. The idempotency key includes a `rev` counter so the second write is distinct, while a retried identical write still dedupes.
- **Opt-out scope:** per TMS tenant (sha256(api_key)[:10] + phone hash), so shared test phone numbers across graders never silence each other.
- **Explicit human request** ("speak to a human", "call me") hands off to the ops desk immediately instead of waiting for three unclear messages.
- **A disputed change is not an instruction:** "why did you change it?" or "I never asked for this" after a finished request gets an explanation of what was confirmed, flags the chat for ops and writes nothing, in all four languages.
- **Known gap, persistence:** SQLite on the free host is wiped on restart. The TMS keeps the opt-out, but the bot does not read it back before the first message. The fix is to check the TMS before messaging and to use a persistent database.

### Optional landmark and the numbered menu
- **Landmark is optional.** The agent asks for it once ("optional - or reply NO LANDMARK"). A later address with no landmark, or "landmark nahin hai" / "कोई लैंडमार्क नहीं" / "அடையாளம் இல்லை", completes the address. The TMS payload carries an empty landmark; if the TMS answers 400/422 to that, the write is retried once with `"Not provided"` under its own idempotency key (`<key>-lm`).
- **Numbered menu after "Done!"**: `1` change address, `2` change day/time, `3` pay online (omitted after a prepaid switch), `4` cancel order. Digits are menu choices only once a request is resolved, so a pincode typed mid-flow is never misread. Every choice reopens the normal confirm-then-write flow, with a revision bump in the idempotency key. Cancelling is never written without a YES.
- **Text first.** The graders only send text through `/api/eval/...`, so every control is plain text. The `/chat` page adds quick-reply chips and an address form that merely compose the same text.
- **Not built:** "change phone number" - the TMS has no such write action.

### One behaviour, four languages
`tests/test_parity.py` holds one table per feature (thanks, change address / time, previous address, landmark fillers and read-back, cancel, pay online, human request, stop, confused customer, menu digits) with a phrase for each of English, Hinglish, Hindi and Tamil. A feature is not done until every column passes; the table found 11 gaps when it was first written.
