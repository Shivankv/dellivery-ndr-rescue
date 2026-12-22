# Discovery note: Dellivery NDR Rescue pilot

Based on the client brief, the kick-off call, 2,000 sample NDR events and 300 labelled sample conversations.

## 1. The problem in one paragraph
About 18% of Dellivery's cash-on-delivery (COD) orders fail on the first attempt (an NDR). Today a 40-person desk in Gurugram phones customers from a spreadsheet. It reaches about 35% of them, usually after the courier has already marked the shipment for return (RTO). Each RTO costs the brand INR 150-200 in two-way freight, and 31% of NDRs on pilot brands currently end as RTO. Brands are leaving over RTO rates.

## 2. Users
| User | What they need |
|---|---|
| **End customer** (Hindi, Hinglish, Tamil, English speakers; some angry or abusive) | Fix the delivery in 1-2 messages, in their language, without being nagged |
| **NDR desk agent** (Fatima's team) | See every conversation, take over any of them, stop doing manual calls for the easy cases |
| **Ops head** (Ritu) | Rescue numbers and cost per rescued shipment, with no promises that brands get billed for |

## 3. Today's process (as described on the call)
1. Courier fails the delivery and the TMS emits an NDR (feed, plus a webhook that sometimes drops events).
2. The desk picks the NDR off a spreadsheet and phones the customer, often hours later.
3. If it is fixable, the desk updates the TMS by hand; otherwise the shipment goes to RTO.

Pain points: slow (not within 30 minutes), low reach (35%), costly, and no visibility for ops.

## 4. What the data says
- **Mix of failure reasons (n=2,000):** customer not reachable 38%, address issue 23%, future delivery requested 14%, refused 13%, COD not ready 12%. All are COD and about half are second attempts.
- **Most of the volume is rescuable by a single message:** a new slot (not reachable plus future delivery = 51%), a corrected address (23%), or a switch to prepaid (12%). Only refusals (13%) lean towards RTO.
- **Language is unknown for 31% of customers** (`preferred_language` is null) and the stated language can differ from the one they write in. The agent must detect language from each message.
- **Sample conversations (n=300):** 94 English, 88 Hinglish, 69 Hindi script, 49 Tamil script. 21 never reply. Every re-attempt in the samples is for 1 or 2 days ahead (the Sunday rule still has to be enforced in code).
- **Not every conversation is a clean path.** 15 are opt-outs, 20 abuse, 18 off-topic, 17 attempts to get a discount, and 11 address cases where the customer first gives a wrong pincode. These "hidden conversation" cases are where the agent is marked hardest.
- **COD value is small** (median INR 899), so an RTO (INR 150-200) is roughly 17-22% of the order value, and the cost of rescuing must stay far below it.

## 5. Success metrics (from the brief, made measurable)
| Metric | Baseline | Pilot target | How we measure |
|---|---|---|---|
| RTO rate on pilot brands | 31% | < 24% | RTOs / NDR shipments, per brand, weekly |
| Re-attempt success | not given | > 70% | Delivered on re-attempt / re-attempts we scheduled |
| Median time to resolve | not given | < 2 h | NDR timestamp to final outcome written to the TMS |
| Time to first message | hours | < 30 min | NDR event time to first customer message |
| Cost per rescued shipment | n/a | < INR 10 | LLM and messaging cost / shipments rescued |

Guardrail metrics: duplicate reschedules (target 0), messages sent after STOP (target 0), promises of refunds or discounts (target 0), PII in third-party logs (target 0).

## 6. Scope
**In scope (5-day pilot):** poll the NDR feed; start the right conversation per reason; reply in the customer's language; collect a structured outcome (new slot, corrected address with pincode check and landmark, switch to prepaid, RTO confirmation); confirm it back; one reminder if there is no reply; polite close on refusal or abuse; STOP opt-out; idempotent write-back to the TMS; per-shipment timeline; ops console with filters, conversation view, human takeover and metrics; PII masking; an eval harness on the 300 samples.

**Non-scope:** a real WhatsApp Business integration (we use a WhatsApp-style web chat); voice calls (bonus only); refunds, discounts or free delivery; dispute handling for orders the customer says they never placed (we mark RTO and do not argue); courier routing; multi-brand billing.

## 7. Key trade-offs
1. **Safety over rescue rate.** We never promise discounts or refunds even if that loses a rescue, because one such promise cost Dellivery a brand.
2. **Exactly-once write-back over speed.** Every write carries an `Idempotency-Key` and goes through a local ledger, because a double booking penalises couriers.
3. **Poll, don't trust webhooks.** The feed is rate limited (30 per minute) and paginated, so we poll with backoff and treat the webhook as a hint only.
4. **Hand over to humans early.** After one reminder, or on anything the agent is unsure about, the case goes to the desk rather than spamming the customer.
5. **No PII to the LLM.** Phone numbers, names and addresses are masked in prompts and logs.

## 8. Risks and mitigations
| Risk | Mitigation |
|---|---|
| TMS returns 500s or loses the response to a write that succeeded | Retries with backoff; read the shipment state before retrying a write; idempotency key |
| Wrong pincode written to the TMS | Call the pincode endpoint before every address write; re-ask on rejection |
| Agent mis-reads Hindi, Hinglish or Tamil | Language detection per message; eval harness by language |
| Customer abuse, off-topic chatter or prompt injection | Classify first; close politely and offer the ops contact; no write-back |
| Legal: messaging after STOP, PII in logs | Opt-out call plus a local block list checked before every send; masking layer with tests |
| LLM cost above INR 10 per rescue | Rules first, small model for extraction, cost tracked per conversation |

## 9. Open questions for the client (week 1)
- Exact definition of "RTO rate" and of a successful re-attempt (delivered, or only attempted)?
- What are the brand-specific tone and allowed actions?
- What do we measure in week 1 of a real rollout? First-message latency, reach, rescue rate by reason and language, duplicate writes (must be 0), opt-out rate, cost per rescue, and desk handovers.
