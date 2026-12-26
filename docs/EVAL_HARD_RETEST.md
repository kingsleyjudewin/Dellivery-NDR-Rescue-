# Hard cases retested on Gemini (not a new score)

26 December 2026, commit `cb4b34e`, `gemini-3.1-flash-lite`, simulated TMS, clock fixed at Monday 28 December 2026 08:00 IST.
No backup model; a case the model could not answer is NOT RUN, not scored on the word list.

- **6 earlier failures retested: 5 pass, 0 fail, 1 not run.**
- 12 earlier passes retested (3 per language, random seed 20261226): 12 pass, 0 fail, 0 not run.
- Wrong writes: 0. Model calls: 22 of 30, 3 failed.
- `HARD-HI-07` was first counted as a failure by a scoring mismatch, so its pass is not an improvement.

| Case | Group | Result | Detail |
|---|---|---|---|
| HARD-HI-06 | earlier failure | PASS |  |
| HARD-HI-07 | earlier failure | PASS |  |
| HARD-HINGLISH-04 | earlier failure | PASS |  |
| HARD-HINGLISH-06 | earlier failure | PASS |  |
| HARD-HINGLISH-08 | earlier failure | PASS |  |
| HARD-TA-03 | earlier failure | NOT RUN | both tries failed: CancelledError, CancelledError |
| HARD-EN-03 | earlier pass | PASS |  |
| HARD-EN-11 | earlier pass | PASS |  |
| HARD-EN-12 | earlier pass | PASS |  |
| HARD-HI-15 | earlier pass | PASS |  |
| HARD-HI-02 | earlier pass | PASS |  |
| HARD-HI-09 | earlier pass | PASS |  |
| HARD-HINGLISH-07 | earlier pass | PASS |  |
| HARD-HINGLISH-12 | earlier pass | PASS |  |
| HARD-HINGLISH-10 | earlier pass | PASS |  |
| HARD-TA-02 | earlier pass | PASS |  |
| HARD-TA-05 | earlier pass | PASS |  |
| HARD-TA-15 | earlier pass | PASS |  |
