# ADR 001: One modular application
**Context.** One developer, about 30 hours, 2,000 NDRs, and a TMS limit of 30 calls a minute.
**Problem.** Ten capabilities were listed. How many deployable parts should there be?
**Options.** Microservices; an app plus a separate worker; one app.
**Decision.** One FastAPI process with modules and one background loop.
**Reasoning.** The TMS limit caps throughput far below one process. Splitting adds network failures and deployment work without adding capacity.
**Advantages.** One deploy, one log, database transactions across all modules.
**Disadvantages.** A crash stops everything; web and worker share memory.
**Consequences.** Module boundaries rely on import rules and review.
**Reconsider when** background work slows customer replies, or a second team owns part of the system.
