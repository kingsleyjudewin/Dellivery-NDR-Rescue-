# ADR 006: Postgres as the work list
**Context.** Work outside requests: sweeps, reminders, unsettled writes, purging.
**Problem.** This work must survive restarts.
**Options.** Synchronous only; Redis with a task queue; Postgres rows claimed with SKIP LOCKED; a separate outbox table.
**Decision.** An async loop in the app claims due rows from `tms_writes` and `cases`. An advisory lock keeps it to one instance.
**Reasoning.** `tms_writes` is already a durable record of work, so a separate outbox would repeat it. Customer writes run in the request, because the evaluator needs the finished result. An opt-out row is retried in the request like any write, and belongs to the loop only after the time budget.
**Advantages.** No extra service; work and state commit together.
**Disadvantages.** Polling every few seconds; stops if the app stops.
**Consequences.** Hosting must be always on.
**Reconsider when** there are thousands of due rows a minute.
