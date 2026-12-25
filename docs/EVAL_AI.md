# AI evaluation

`scripts/eval_ai.py`, 25 December 2026 19:04 IST. Real privacy gate, `gemini-3.1-flash-lite` and rules; fake TMS; clock fixed at Monday 28 December 2026, 08:00 IST.
Gold set: 300 conversations, 279 with messages. Scored 274 (5 left out: they contain a prompt example, or --limit). The 21 silent ones need the Phase 3 worker.

| Language | Action | Slot | Date | Address | Language | Conversations with a wrong write |
|---|---|---|---|---|---|---|
| en | 100.0% (85/85) | 100.0% (31/31) | 100.0% (31/31) | 100.0% (21/21) | 98.8% (84/85) | 0 |
| hi | 100.0% (59/59) | 100.0% (21/21) | 100.0% (21/21) | 100.0% (6/6) | 100.0% (59/59) | 0 |
| hinglish | 100.0% (83/83) | 100.0% (27/27) | 100.0% (27/27) | 100.0% (22/22) | 97.6% (81/83) | 0 |
| ta | 100.0% (47/47) | 100.0% (18/18) | 100.0% (18/18) | 100.0% (6/6) | 100.0% (47/47) | 0 |
| all | 100.0% (274/274) | 100.0% (97/97) | 100.0% (97/97) | 100.0% (55/55) | 98.9% (271/274) | 0 |

Language is the language the agent replies in at the end. The model's own label for the messages it saw: en 100.0% (57/57), hi 100.0% (51/51), hinglish 100.0% (59/59), ta 100.0% (38/38).

## Model calls
- The key is on Google's free tier (11 inputs a minute here). A refused input was tried again, up to 3 times.
- 127 calls for 103 distinct inputs; 24 failed ({'timeout': 23, 'http 429': 1}); 0 inputs ended as `unclear` after both tries.
- Latency: median 2091 ms, 95th percentile 6002 ms.
- Tokens: 56348 in, 6501 out. Cost $0.0238, about ₹0.0204 per answered call (answered calls only).

## What this does and does not show
- **Not a held-out result.** The gold set was visible while the word lists and rules were written, its openings
  repeat (103 distinct model inputs), and the 60 hard messages in 10 have not been written.
- A refused or timed-out input was retried by the evaluator. The app itself tries twice.
- The 3 language misses are a bare "STOP", which carries no language.

## The first paced run, before the fix
Action 98.9%, language 86.9%. Three action failures were inputs the provider refused or timed out on every try.
36 language failures: addresses are handled locally, so they kept the city's language. Fixed in 0d4c222.
An earlier unpaced run was thrown away: the free tier refused 306 of 325 calls.
