# Walkthrough prep (talk track, not a deliverable)

## 1. Role-play: "your agent rescheduled my customer wrongly" (to Ritu, Dellivery ops head)
Say it in this order, calmly, in plain words:
1. **Acknowledge and own it.** "You're right, that re-attempt was wrong for this customer. I'm sorry; here's what happened and what I did."
2. **Facts from the timeline (console → shipment timeline):** what the customer wrote, what the agent read back, whether they said YES, and the TMS write with its idempotency key.
3. **Contain first.** Take over the conversation in the console, correct the slot with the customer, and check at the TMS that there is exactly one re-attempt (not two). The courier must not be penalised.
4. **Cause, in one sentence.** Examples: the customer's "kal" or weekday was ambiguous; they said YES to a read-back they did not read; a TMS outage hid the write result and the desk re-did it by hand.
5. **Prevention.** Read-back plus YES (already there), Sunday/window checks, one idempotent write per (NDR, action, payload), and flagging any case where the customer changes their mind after YES for the desk.
6. **What I need from you.** The AWB, and permission to add the case to the eval set.
Do not blame the customer, the TMS or the model. Do not promise "it won't happen again"; promise the safeguards.

## 2. Scoping trade-offs (have a one-liner for each)
* Web chat instead of a real WhatsApp integration: faster to prove the loop; the channel is a thin adapter.
* Rules before LLM: deterministic on the legal/commercial risks (STOP, no promises), cheap, testable. LLM only as masked fallback.
* Confirm-then-write: one extra message per rescue, in exchange for no mis-writes at the TMS.
* Polling over webhooks: the TMS drops webhook events; the webhook is only a hint to poll sooner.
* Skipped bonus: the voice call, because the core had to be correct first. The pincode check and Hindi/Tamil replies are built.
* Free hosting with SQLite: no cost, but a restart wipes chats and the local STOP list. The TMS still has the opt-out; reading it back before messaging is the next fix.

## 3. What to measure in week 1 of a real rollout
* **Reach:** share of NDRs messaged within 30 minutes; first-message latency (p50/p95).
* **Response and rescue rate** by reason code, language and brand; re-attempt success (delivered) against the 70% target.
* **Safety counters, target zero:** duplicate re-attempts, messages after STOP, promise-type wording, PII in logs.
* **Quality:** handover rate to the desk and why; abuse/off-topic rate; wrong-language replies; customers who change their mind after YES.
* **RTO rate** on pilot brands against a matched control (31% baseline, <24% target), median time to resolve (<2 h), ₹ per rescued shipment (<₹10).
* **Reliability:** TMS error rate, 429s, writes in "unknown" state, time to retry.
