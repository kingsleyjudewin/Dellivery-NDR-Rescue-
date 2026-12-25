# ADR 005: Save, send with a stable key, read back
**Context.** The TMS fails often and may lose the response to a successful write.
**Problem.** A timeout does not say whether the write happened.
**Options.** Retry blindly; never retry; retry with a stable key and read back.
**Decision.** Save the write, mark it unknown, send with a stored key, retry the identical request, then read back. Unsettled writes go to the desk.
**Reasoning.** Karan confirmed that the TMS dedupes by key. The docs only say that a key is accepted, so it must be tested.
**Advantages.** Safe across timeouts, crashes and restarts.
**Disadvantages.** One extra read per write, against a tight limit.
**Consequences.** Customers may hear "we will confirm shortly". Opt-out uses the same table as an outbox: suppression is local and immediate, sync follows.
**Reconsider when** the probe shows keys are not honoured. Set `TMS_KEYS_DEDUPE=false`: unknown bookings are then read back, never resent.
