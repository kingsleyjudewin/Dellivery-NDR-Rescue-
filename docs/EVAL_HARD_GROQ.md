# Hard test on the backup model (openai/gpt-oss-20b), after fixes. Not comparable with the Gemini scores

`scripts/eval_hard.py` at commit `a317352`. 60 conversations; real model, fake TMS, clock fixed at Monday 28 December 2026 08:00 IST.

| Language | Passed | Reply language right | Wrong writes | Missed opt-outs | Wrong desk handoffs |
|---|---|---|---|---|---|
| en | 14/15 | 14/15 | 0 | 0 | 1 |
| hi | 9/15 | 15/15 | 2 | 0 | 0 |
| hinglish | 12/15 | 13/15 | 0 | 0 | 0 |
| ta | 12/15 | 15/15 | 0 | 0 | 0 |
| all | 47/60 | 57/60 | 2 | 0 | 1 |

Model calls: 71, of which 6 failed ({'http 400': 6}). Messages by path: {'backup': 1, 'llm': 66, 'rules': 50, None: 2}.

## Failures

| Case | What happened |
|---|---|
| HARD-EN-15 | missing reattempt; handed to the desk |
| HARD-HI-01 | missing reattempt |
| HARD-HI-03 | missing reattempt |
| HARD-HI-05 | wrong write: [('rto', {'reason': 'customer request'})]; missing reattempt |
| HARD-HI-07 | wrong write: [('address', {'city': 'Nagpur', 'line1': 'मकान नंबर 14, दूसरी गली, कमला नगर', 'pincode': '110016', 'landmark': 'हनुमान मंदिर'})]; missing address |
| HARD-HI-14 | not handed to the desk |
| HARD-HI-15 | missing reattempt |
| HARD-HINGLISH-01 | missing reattempt |
| HARD-HINGLISH-06 | missing rto |
| HARD-HINGLISH-13 | question not answered |
| HARD-TA-03 | missing reattempt |
| HARD-TA-06 | missing rto |
| HARD-TA-15 | not handed to the desk |
