# Walkthrough

## One message, end to end
The customer types **"kal shaam ko aa jao"** (come tomorrow evening) on the chat page.

| # | Where | What happens |
|---|---|---|
| 1 | `app/api/chat.py` `send` | Checks the signed link and the body. (Evaluators use `app/api/eval.py` `message`.) |
| 2 | `app/cases/service.py` `Service.handle_message` | Saves the message (`store.save_customer_message`). STOP is handled at once, before any waiting. |
| 3 | `store.lease` | One message at a time per case; `store.answered` returns the old reply to a repeated send. |
| 4 | `Service._process` | If the desk owns the case or the phone opted out: record only, say nothing. |
| 5 | `app/agent/privacy.py` `prepare` | Decides locally (STOP, yes/no, addresses) or masks the text for the model. |
| 6 | `Service._ask_model` → `app/agent/understand.py` `understand` | One call, one retry: returns intent, day, slot, language. On failure Groq, then `agent/backup.py` `recognise`. |
| 7 | `Service._decide` → `app/agent/rules.py` `decide` | `_reschedule` turns "tomorrow, evening" into a date with `agent/dates.py` `resolve_date`, and asks for a yes. |
| 8 | `Service._carry_out` → `store.send_guarded` | Saves the reply only if nothing changed meanwhile (version, owner, opt-out). |

Then the customer says **"haan"** (yes):

| # | Where | What happens |
|---|---|---|
| 9 | `privacy.prepare`, `rules.decide` → `_confirmed` | A local yes. No model call. |
| 10 | `Service._write` → `store.begin_write` → `tms/writer.py` `create` | The write and its idempotency key are committed before anything is sent. |
| 11 | `Writer.run` → `_send_once` → `tms/client.py` `post_action` → `tms/limiter.py` `acquire` | Marked "unknown", then sent. A lost answer is retried with the same key and bytes. |
| 12 | `Service._finish` | The TMS accepted, so the customer is told "booked". |
| 13 | `app/worker.py` `retry_writes` → `Writer._read_back`, `tms/verify.py` `shows` | Reads the shipment and marks the write verified (inline when no worker runs). |

## Ten likely questions
1. **Can the AI promise a discount?** No. It returns labels only; every sentence sent is approved wording.
2. **What if the AI is wrong?** The customer sees the date or address and must say yes before anything is written.
3. **How do you avoid double booking?** Save first, one stable `Idempotency-Key`, a unique index for one live
   booking, read back. If the TMS ignored keys, set `TMS_KEYS_DEDUPE=false`: unknown writes are then never resent.
4. **What if the process dies mid-write?** The row says "unknown" from before the send; the worker retries it.
5. **What reaches the AI provider?** Masked text, the failure reason and our last question. Addresses are parsed
   here. Masking is not perfect (05, "Limits of redaction").
6. **What happens on STOP?** Recognised without the model, committed at once, confirmation sent, then silence.
7. **How does takeover stop the agent mid-reply?** The reply is saved only if owner and version are unchanged.
8. **Why not a 14-state machine or agents?** Five stages plus owner and write status express every case.
9. **What does a rescue cost?** An estimate of ₹0.92 on test data; see `NOTE.md` for what it includes.
10. **Would it scale to 2,000 NDRs?** Storage yes. The limits are 30 TMS calls a minute per key, the free model
    quota and a single instance.

## What broke and how it was fixed
The full list with commit ids is `docs/BUILD_LOG.md`. The ones worth telling:
- **A correction was lost and the old slot booked.** Any sentence with a comma was taken for an address. Now only
  short comma fragments are.
- **STOP on one test order silenced all of them.** Sandbox test orders share a phone; eval tenants now block by AWB.
- **20 conversations at once left bookings unsent.** Writes now have reserved places and read-backs wait.
- **The first AI evaluation failed on rate limits** (306 of 325 calls). Calls are paced and retried.
- **The chat page crashed in new browsers.** An effect returned a promise; found by screenshotting every page.

## Where AI is used, and where it is not
**Used:** one call per message to label intent, day, slot, question, language and abuse.

**Deliberately not used:** writing replies; deciding what to do; reading addresses or pincodes; working out dates;
recognising STOP; talking to the TMS; anything with money.
