# ADR 004: One labelling call, approved replies
**Context.** Open phrasing in four languages; a ban on promises and on addresses in AI logs.
**Problem.** How much should the LLM control?
**Options.** An agent with tools; LLM labels plus LLM replies; LLM labels plus approved wording; keywords only.
**Decision.** The LLM returns fixed fields. Code decides. Replies come from `replies.yaml`. Addresses are parsed locally, and address-like text is never sent to the LLM (amended 25 Dec 2026).
**Reasoning.** Keywords fail on "stop wasting my time". Free replies can promise discounts. Tools would let a customer's message reach the TMS.
**Advantages.** One call per message, testable output, no invented promises.
**Disadvantages.** Replies are less varied; new situations need new wording. During address collection, a remark without a listed cue is not understood. Redaction can still miss free-form personal data.
**Consequences.** Every template needs four languages.
**Reconsider when** judges or customers find replies stiff: allow rephrasing with a check that dates and facts are unchanged.
