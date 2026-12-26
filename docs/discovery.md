# Discovery note: Dellivery NDR Rescue pilot

Sources: client brief, kick-off call, 2,000 sample NDR events, 300 labelled conversations.

## 1. Problem
About 18% of Dellivery's cash-on-delivery (COD) orders fail on the first attempt (an NDR). **Today,** a 40-person desk phones customers from a spreadsheet, often hours later, and updates the TMS by hand. It reaches about 35%, usually after the courier has marked the shipment for return (RTO). Each RTO costs the brand ₹150–200, 31% of NDRs on pilot brands end as RTO, and brands are leaving over it.

## 2. Users
- **End customer:** fix the delivery in 1–2 messages, in their own language, without nagging.
- **NDR desk** (Fatima's team): see every conversation, take over any, stop calling for easy cases.
- **Ops head** (Ritu): rescue numbers and cost, with no promises that brands get billed for.

## 3. What the data says
- **Reasons (n=2,000):** not reachable 38%, address issue 23%, later delivery 14%, refused 13%, COD not ready 12%. Only refusals lean towards RTO; a new slot, a corrected address or prepaid could fix the rest.
- **Language** is unknown for 31% of customers, so we detect it from each message.
- **Messy cases (n=300):** 21 never reply, 20 abusive, 18 off-topic, 17 want a discount, 15 opt out, 11 first give a wrong pincode.
- **Value:** the median order is ₹899, so one RTO costs roughly 17–22% of it.

## 4. Success metrics
| Metric | Baseline | Target | Measured as |
|---|---|---|---|
| RTO rate, pilot brands | 31% | < 24% | RTOs / NDR shipments |
| Re-attempt success | not given | > 70% | Delivered / re-attempts booked |
| Median time to resolve | not given | < 2 h | NDR to outcome in TMS |
| Time to first message | hours | < 30 min | NDR to first message |
| Cost per rescue | n/a | < ₹10 | LLM + messages / rescues |

**Must stay at zero:** duplicate reschedules, messages after STOP, refund or discount promises, PII in prompts or logs.

## 5. Scope
**In:** NDR polling; chat in four languages; new slot, address with pincode check, prepaid or RTO, each confirmed by the customer; one reminder; STOP; idempotent TMS write-back; shipment timeline; ops console with takeover and metrics; PII masking; eval on the 300 samples.

**Out:** real WhatsApp (we use a WhatsApp-style web chat), voice calls, refunds or discounts, disputes, courier routing, billing.

## 6. Trade-offs
1. **Safety over rescue rate.** No discount or refund promises: one such promise cost Dellivery a brand.
2. **Exactly-once writes over speed.** A double booking penalises couriers, so every write has an idempotency key.
3. **Polling over webhooks.** The webhook drops events, so it is only a hint to poll sooner.
4. **Early handover.** After an unanswered reminder or repeated unclear messages, the desk takes over.

## 7. Risks and mitigations
- **TMS errors or lost replies:** back off and retry with the same idempotency key.
- **Wrong pincode:** check it before every address write.
- **Misread language:** the customer confirms before any change; eval by language.
- **Message after STOP, or a PII leak:** do-not-message list, masking before any prompt or log, both tested.
- **Cost above ₹10 per rescue:** rules first, LLM only as backup, cost tracked.

## 8. Open questions for the client
- Does "re-attempt success" mean delivered, or only attempted?
- Which tone and actions does each brand allow?
- Who owns the handover queue, and during what hours?
