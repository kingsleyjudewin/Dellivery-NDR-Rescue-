# Hard test: first score

`scripts/eval_hard.py` at commit `e3847b6`. 60 conversations; real model, fake TMS, clock fixed at Monday 28 December 2026 08:00 IST.

| Language | Passed | Reply language right | Wrong writes | Missed opt-outs | Wrong desk handoffs |
|---|---|---|---|---|---|
| en | 15/15 | 14/15 | 0 | 0 | 0 |
| hi | 13/15 | 15/15 | 1 | 0 | 1 |
| hinglish | 12/15 | 14/15 | 1 | 0 | 0 |
| ta | 14/15 | 15/15 | 1 | 0 | 0 |
| all | 54/60 | 58/60 | 3 | 0 | 1 |

Model calls: 80, of which 17 failed ({'timeout': 16, 'http 503': 1}). Messages by path: {'llm': 65, 'rules': 53, None: 1}.

## Failures

| Case | What happened |
|---|---|
| HARD-HI-06 | missing rto; handed to the desk |
| HARD-HI-07 | wrong write: [('address', {'city': 'Nagpur', 'line1': 'मकान नंबर 14, दूसरी गली, कमला नगर', 'pincode': '110016', 'landmark': 'हनुमान मंदिर'})]; missing address |
| HARD-HINGLISH-04 | missing reattempt |
| HARD-HINGLISH-06 | missing rto |
| HARD-HINGLISH-08 | wrong write: [('address', {'city': 'Nagpur', 'line1': 'Flat 302 Shanti Apartments Sector 21, pin hai', 'pincode': '560038', 'landmark': 'reliance fresh'})]; missing address |
| HARD-TA-03 | wrong write: [('reattempt', {'date': '2026-12-29', 'slot': 'evening'})]; missing reattempt |

## Correction: HARD-HI-07 was a scoring mismatch, not a wrong address

The test set expects the house line with Hindi digits (मकान नंबर १४). The app stores digits as 0-9
(मकान नंबर 14). The landmark and pincode are identical, and so is the house line once both sides use 0-9.
The scorer now converts digits on both sides of an address comparison, and nothing else. The table above
is left as it was measured.

| Score | en | hi | hinglish | ta | all | Wrong writes |
|---|---|---|---|---|---|---|
| As measured | 15/15 | 13/15 | 12/15 | 14/15 | 54/60 | 3 |
| With the correction | 15/15 | 14/15 | 12/15 | 14/15 | 55/60 | 2 (HINGLISH-08, TA-03) |
