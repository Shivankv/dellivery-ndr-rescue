# Dellivery NDR Rescue

An AI agent that reaches customers of failed cash-on-delivery shipments on a WhatsApp-style chat, in their own
language (English, Hindi, Hinglish, Tamil), fixes what can be fixed (new slot, corrected address, switch to prepaid),
writes the outcome back to the TMS **exactly once**, and gives the NDR desk a console to watch and take over.

India AI Open, Round 2, FDE Build. Discovery note: [`docs/discovery.md`](docs/discovery.md). TMS API as published: [`docs/tms_api.md`](docs/tms_api.md).
## Try it live

- **Customer chat (WhatsApp-style):** https://dellivery-ndr-rescue-kh2x.onrender.com/chat. Pick a brand, a situation and a language, then reply as the customer.
- **Ops console:** https://dellivery-ndr-rescue-kh2x.onrender.com/. Your chat appears here within a few seconds. Click it to see the conversation, the rescue journey and the timeline.

No login is needed. Demo chats save to a built-in practice TMS, so no real data is changed. If the app has been asleep, the first page can take up to a minute to load.

```
TMS NDR feed ──poll (+webhook hint)──► Service ──► Agent (rules; optional LLM fallback, PII masked)
 (50/page, 30 req/min, flaky)             │   ▲                 │
                                          │   └─ customer chat ◄┘     (static/chat.html, WhatsApp-style)
                                          ▼
                       Write ledger (Idempotency-Key) ──► TMS write-back (retry/backoff/limiter)
                                          │
                              SQLite: conversations · messages · per-shipment timeline · opt-outs
                                          ▼
                                 Ops console (static/index.html)
```

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env            # put your TMS key in TMS_API_KEY; LLM_API_KEY is optional
python -m pytest                # 360 tests, offline
python scripts/eval.py          # 300 sample conversations through the real agent (offline)

# Try it with no network: in-memory fake TMS + the 2,000 sample NDRs
DEMO_MODE=true uvicorn --factory app.main:app_factory --port 8000
#   open http://localhost:8000 , click "Seed demo (25)", pick a conversation, "Open customer chat"

# Against the real sandbox
curl -X POST $TMS_BASE_URL/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"my-team"}'   # get a key
python scripts/probe_tms.py $TMS_BASE_URL      # checks the real response shapes (prints no secrets)
python scripts/live_smoke.py $TMS_BASE_URL     # plays 6 scenarios through the eval hooks, then reads the TMS back
POLL_ENABLED=true TMS_API_KEY=... uvicorn --factory app.main:app_factory --port 8000
```

Docker: `docker build -t ndr . && docker run -p 8000:8000 --env-file .env ndr`.

**Automated-test hooks** (on by default because the brief does not name its env flag; set `EVAL_HOOKS_ENABLED=false` to switch them off):
`POST /api/eval/conversations {"awb","tms_api_key"}` reads that NDR from the TMS with that key, starts the conversation and returns
`{"conversation_id","messages":[{"text"}]}`; `POST /api/eval/conversations/{id}/messages {"text"}` returns the agent's replies
`{"messages":[{"text"}]}` after any TMS write-back has completed.

### Optional: use your own LLM key

The app works without one. To let an LLM classify messages the rules cannot place, put these in `.env` (or your host's environment settings) and restart:

```
LLM_PROVIDER=gemini
LLM_API_KEY=your-key
LLM_MODEL=
```

`LLM_PROVIDER` is `gemini`, `anthropic` or `openai`. A blank `LLM_MODEL` uses the default (`gemini-3.5-flash-lite`, `claude-haiku-4-5`, `gpt-4o-mini`). `GET /healthz` shows `"llm": true` when it is on. Keep real keys in `.env` only; it is git-ignored.

## How each requirement is met

| Req | Where | What it does |
|---|---|---|
| M1 Discovery | `docs/discovery.md` | Users, process, metrics, scope/non-scope, risks |
| M2 TMS integration | `app/tms.py` | Exponential backoff + jitter on 5xx/timeouts, sliding-window limiter at 28/min, `Retry-After` on 429, pagination, `Idempotency-Key` on every write. A write with no key is never retried after an ambiguous failure. |
| M3 Conversation agent | `app/agent.py`, `app/nlu.py`, `app/templates.py` | Right opening per failure reason; replies in the customer's language, switching if they switch; structured outcome; reads it back and waits for YES; one reminder, then ops; polite close on refusal/abuse |
| M4 Write-back + timeline | `app/service.py`, `app/store.py` | Deterministic idempotency key per (NDR, action, payload) + a local ledger; lost responses are retried with the same key; unknown outcomes are re-sent by the tick loop; every event goes on a per-shipment timeline |
| M5 Ops console | `static/index.html` | Live list with filters (status, reason, language, brand, needs ops), rescue journey from failed delivery to saved in TMS, conversation view, human takeover/release, reply box, plain-language timeline with optional technical details, metrics (contacted, rescued %, returns, time to resolve, ₹ per rescue) and rescue rate by reason, language and brand |
| M6 Safety | `app/pii.py`, `app/templates.py`, `app/service.py` | PII masked before any LLM prompt and in all logs (log filter); the agent's vocabulary has no refund/discount/free-delivery wording; STOP blocks locally first, then calls the TMS opt-out, and the customer is never messaged again (also for new NDRs of the same phone) |
| G1 Eval harness | `app/evaluation.py`, `scripts/eval.py` | Outcome accuracy by action and language, reply-language match, promise-word check, ₹ per rescued shipment |
| G2 Per-brand config | `config/brands.json`, `app/brands.py` | Tone, allowed actions and languages per brand |

## Design decisions worth knowing

* **Confirm, then write.** Every state-changing outcome (slot, address, prepaid, RTO) is read back and needs a YES. This matches
  every sample conversation and means a mis-parse cannot reach the TMS.
* **The LLM can never opt anyone out.** In a live test it read "I do not want this thing anymore" as opt-out, so only the deterministic STOP rules can do that.
* **Rules first, LLM second.** STOP, abuse, slots, pincodes and yes/no are deterministic and testable. An LLM (optional, any of
  Anthropic/OpenAI/Gemini via `LLM_PROVIDER` + `LLM_API_KEY`) only classifies messages the rules cannot place, and sees masked text only.
  With no key the agent still runs; unclear messages are steered back twice, then handed to the desk.
* **Address needs a house number and a 6-digit serviceable pincode; the landmark is optional.** It is asked for once, and "no landmark" skips it. A bad pincode is rejected before any write.
* **Numbered menu after "Done!":** change address, change day/time, pay online, cancel. Every change is confirmed with YES again.
* **Idempotency is belt and braces:** header at the TMS, plus a local ledger so a restart or a repeated YES can never re-send.
* **Opt-out before network.** The local block list is written before the TMS call, so a TMS outage cannot cause a message after STOP.

## Results on the provided data

`python scripts/eval.py` replays all 300 sample conversations: **300/300 outcomes correct**, 100% reply-language match, no promise words.
Cost per rescued shipment is about **₹1.6** with rules only (assumes ₹0.35 per message; set `MSG_COST_INR` to the real price).
*Caution:* the samples are templated and the parser was tuned on them, so the hidden conversations will test generalisation. `tests/test_nlu.py`
and `tests/test_flows.py` add phrasings that are not in the samples (clock times, weekdays, address over several messages, changes of mind).

## Not verified / known limits (be honest about these)

* The sandbox was not reachable while building, so the client was written from its docs page. `scripts/probe_tms.py` was then run
  against the live sandbox and confirmed the shapes the client reads (`data` + `next_page`, `serviceable`, shipment timeline,
  same-key re-attempt dedupe). Recorded in `docs/tms_api.md` and locked in by `tests/test_real_shapes.py`. `scripts/live_smoke.py` then drove re-attempt (English, Hindi), address (with a bad pincode first),
  prepaid (Tamil) and RTO end to end and read the TMS state back. Opt-out was then confirmed live too (`opted_out: true`, ledger `done`). The 429 behaviour is covered by the mock TMS tests but was not triggered live.
* The brief does not name the env flag for the test hooks, so they are on by default; `EVAL_HOOKS_ENABLED=false` turns them off.
* Channel is a web chat (allowed by the brief). No real WhatsApp/Telegram/Twilio integration and no outbound voice call.
* The console has no login. Put it behind your platform's auth before any real use. The SQLite DB holds customer PII by design (first-party).
* Hindi/Tamil templates were written without a native-speaker review.
* SQLite is wiped when the free host restarts or redeploys: chats, timelines and the local STOP block list are lost. The TMS still records the opt-out, but the bot does not yet read it back before messaging. Production needs a persistent database, so that an opt-out is never forgotten.
* The LLM is a backup only: it is asked when the rules find nothing to act on, picks from a fixed set of intents, and can be slow or unavailable on the free tier. Nothing is written to the TMS without the customer confirming.

## Feature status

| Feature | Status |
|---|---|
| M1 Discovery note | Done (`docs/discovery.md`) |
| M2 TMS client (retry, backoff, limiter, pagination, idempotency) | Done, verified live |
| M3 Conversation agent (4 languages, reminder, polite close) | Done |
| M4 Write-back and per-shipment timeline | Done: re-attempt, address, prepaid, RTO and opt-out all verified live |
| M5 Ops console (filters, conversation view, takeover, metrics) | Done, no login |
| M6 Safety (PII masking, no promises, STOP) | Done |
| G1 Eval harness, G2 per-brand config | Done |
| Bonus: pincode serviceability check | Done; the pincode endpoint is called before any address write |
| Bonus: replies in Tamil and Hindi script | Done |
| Bonus: outbound voice call | Not built |
| Real WhatsApp, Telegram or Twilio channel | Not built (web chat only) |
| Console login | Not built |

## Test logins

None. The console at `/` and the chat at `/chat?c=<conversation_id>` have no authentication. Demo mode (`DEMO_MODE=true`) needs no key.

## AI usage log

This project was built with Claude (Anthropic) as a coding assistant: it drafted the code, tests, templates and docs from the problem
statement and pilot pack. I refined the code through testing, with Claude's help in debugging as well. I ran the tests, the 300-sample eval and the live sandbox probes myself, and reviewed the results.
At runtime the agent is rules-based. The LLM fallback is off unless `LLM_PROVIDER` and `LLM_API_KEY` are set. **On the live deployment it is on** (Gemini `gemini-3.5-flash-lite`, free tier), and is asked only about messages the rules cannot place. The message is masked first (phone numbers, pincodes, house numbers, name and address); note that Google may use free-tier prompts to improve its products. The LLM cannot opt a customer out. The 300-sample eval figures above are for rules only.
Hindi and Tamil templates were AI-written and have not had a native-speaker review.


## Behaviour notes (added after hardening)
- **Reopen after confirmation:** if a customer changes their mind after "Done!" (new day/slot, new address, or prepaid to RTO), the conversation reopens, asks for a fresh YES and writes again under a new idempotency key (rev bump). RTO is final and never reopens.
- **Tenant-scoped opt-out:** the local STOP block list is keyed by TMS API key plus phone hash, so one tenant's opt-outs never leak into another's.
- **Robustness suite:** `tests/test_robustness.py` runs 76+ messy messages (typos, slang, Hinglish, Hindi, Tamil, Tanglish, wallets, landmarks, human-handoff, injection) through the agent.
- **Try it yourself:** open `/chat`, pick a brand, situation and language; the bot opens the conversation and you reply as the customer. Demo chats use a private in-memory sandbox TMS (never a real tenant) and also show up in the ops console.

## Bonus: pincode serviceability check

_Wrong area for the pincode:_ if the address names a locality ("HSR Layout") and none of the places the pincode covers matches it, the bot questions it once, listing the places the pincode covers; the same address sent again goes ahead. These two directory warnings are shown to real and demo customers, not to the automated `/api/eval/...` conversations, where the TMS decides alone.

_Unknown pincodes:_ if the India Post directory definitely has no such pincode, the bot asks the customer to check it once; if they send the same pincode again it goes ahead (the TMS has already said it is serviceable, and the directory can lag behind new pincodes).
- Every address is checked against the TMS (`GET /v1/pincodes/{pin}`): not 6 digits -> asked again; valid but not serviceable -> the customer is asked for another pincode. Nothing is written until the customer confirms.
- Optional enrichment (`PINCODE_LOOKUP`, on by default): only the 6-digit pincode is sent to a free India Post lookup. If the city on file does not fit the pincode's district and the customer named no city, the district is used so a wrong city is not written back. It times out in ~3 s and fails open, so the chat never depends on it. Set `PINCODE_LOOKUP=false` to disable.
