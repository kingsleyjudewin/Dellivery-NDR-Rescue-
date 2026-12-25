# Backup evaluation (no LLM)

`scripts/eval_ai.py --backup-only`, 25 December 2026 19:17 IST. Every model call fails, so this measures the privacy gate, the word-matching backup and the rules.
Gold set: scored 274 conversations. Not held out: the word lists were written with the gold set visible.

| Language | Action | Slot | Date | Address | Language | Conversations with a wrong write |
|---|---|---|---|---|---|---|
| en | 92.9% (79/85) | 100.0% (31/31) | 100.0% (31/31) | 100.0% (21/21) | 97.6% (83/85) | 0 |
| hi | 93.2% (55/59) | 100.0% (21/21) | 100.0% (21/21) | 100.0% (6/6) | 100.0% (59/59) | 0 |
| hinglish | 91.6% (76/83) | 100.0% (27/27) | 100.0% (27/27) | 100.0% (22/22) | 77.1% (64/83) | 0 |
| ta | 85.1% (40/47) | 100.0% (18/18) | 100.0% (18/18) | 100.0% (6/6) | 100.0% (47/47) | 0 |
| all | 91.2% (250/274) | 100.0% (97/97) | 100.0% (97/97) | 100.0% (55/55) | 92.3% (253/274) | 0 |

## 20 conversations at once with the LLM answering 429 to everything
`tests/test_llm_outage.py`, fake TMS: **18 of 20 reached the right outcome, 0 wrong writes.** The two misses were an
abusive message left open and one online-payment request sent to the desk.
With the real TMS limit (28 calls a minute, one key) all 7 writes stayed `pending` and the customers were told the
team would confirm: the 20 starts used most of the minute. The worker sends such writes later.
The first run was 16 of 20: a negation in one sentence cancelled a payment request in the next.
