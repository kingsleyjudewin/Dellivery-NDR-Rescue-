# ADR 003: PostgreSQL constraints as the final guard
**Context.** Double booking and messages after takeover or opt-out are the costliest errors.
**Problem.** Application checks fail under concurrency.
**Options.** Checks in code; SERIALIZABLE isolation; unique indexes with guarded statements.
**Decision.** Unique partial indexes, guarded single statements and a time-limited lease, at default isolation.
**Reasoning.** An index cannot be bypassed by a bug. Row locks must not be held during network calls, so a lease is used instead.
**Advantages.** Tested: 20 parallel bookings leave one; a send after takeover or opt-out inserts nothing.
**Disadvantages.** Some rules live in SQL; a crashed request blocks its case for up to 90 seconds.
**Consequences.** Schema changes need `check_schema.py` to pass.
**Amended 25 Dec 2026.** The sandbox replaces the earlier booking. `one_live_reattempt` now ignores a settled booking that the customer has replaced (`replaced_at`).
