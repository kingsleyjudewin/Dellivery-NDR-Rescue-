# Test runs
Moved from the README. Each line is a separate run; do not add them up.

**27 December 2026, about 15:41 IST** (deployed `9616c0c`, voice on, spare sandbox key, TMS read after each step)
| Test | Result |
|---|---|
| README "Try it" steps on the live desk, reviewer login already signed in, 16:00: send, take over, reply, hand back | PASS: each step matched the screen |
| Evaluation endpoints: "Tomorrow evening", then "Yes" | PASS: one booking, only after the yes |
| Browser voice call on the live app, in Tamil, 15:42: a day and time, then a yes | PASS: date read back, then "booked" (Monday 28 December, morning). Read from the TMS afterwards (`DLV9BB1100393`): one booking, Monday 28 December, morning. Started with **Talk by voice** |

Voice calls on a local build before that day's deploy (real Sarvam, simulated TMS, word lists only): an English booking,
a Tamil booking, a change of mind (only the last choice booked) and an opt-out passed. One first try asked again because
"Right" is not in the yes list. Not tested by voice on the live app: English, and silence then hang-up.

**27 December 2026, 00:33 to 00:40 IST** (deployed `ffd6dfd`, confirmed by `/healthz`; real browser, live sandbox
and model; TMS read after each write; 4 customer messages needed the model, at most 8 AI calls)
| Test | Result |
|---|---|
| Signed out, following this README: sign in, filter, open a case and its chat, send, take over, reply, hand back | PASS: the desk reply showed in the chat; the agent stayed silent while the case was held |
| Same case after hand back: a day, then `yes` | PASS: one booking in the TMS; case closed |
| Evaluation endpoints (spare sandbox key): full booking in Hinglish | PASS: one booking, only after the yes |
| Sunday request, on a Sunday | PASS: Monday offered; booked only after the yes |
| 5-digit pincode, then a correct one | PASS: refused and named, nothing changed; then one address change |
| Address in Tamil | PASS: read back in Tamil; one address change after the yes |
| Architecture diagram on GitHub and every link in this README, signed out | PASS |

Seen live for the first time on 27 December: the reviewer's chat and reply, and the Sunday and short-pincode
replies. Still offline only: log and prompt masking changes, per-brand settings, the chat page's message limit,
"Close case" by the reviewer, and the reviewed Tamil Sunday line.

**25 December 2026** (app run locally, live sandbox and model unless said)
| Run | Result | Report |
|---|---|---|
| 37 conversations through the evaluation endpoints | 34 passed; 29 TMS writes verified | `EVAL_LIVE.md` |
| Gold set, real model, simulated TMS (not held out) | Action 100% of 274, no wrong write | `EVAL_AI.md` |
| Word list only, simulated TMS | Action 91.2%, no wrong write | `EVAL_BACKUP.md` |
| Hard set, first score, simulated TMS | 54 of 60; 3 failures scored as wrong writes, one of them a scoring mismatch | `EVAL_HARD_FIRST.md` |
| Hard set, backup model only, after fixes | 47 of 60; 2 wrong writes | `EVAL_HARD_GROQ.md` |

On 26 December, on Gemini with a simulated TMS: **6 earlier failures retested: 5 pass**, 1 not run (the model timed out twice).
12 earlier passes retested: all pass. No wrong write. This is not a new score out of 60 (`EVAL_HARD_RETEST.md`).

**26 December 2026** (the deployed app, real browser, live sandbox; 14 free-text messages)
| Test | Result |
|---|---|
| While the sandbox refused all writes (about 16:30 until between 16:52 and 17:01 IST) | Customers heard "noted, will confirm shortly", never "booked"; replies took about 70 s |
| Booking, address, payment and STOP saved during the outage | All arrived after it, each exactly once |
| New booking, address, online payment, return, STOP on a separate key | PASS, one change each in the TMS |
| Takeover, second operator refused, silence, hand back | PASS |
| Inbox filters, analytics counts, phone width, sign out | PASS |
| Worker contacting new failures after the fix (when two brands were set) | PASS: 50 new cases, those two brands only |
| Two-browser live test at 17:17 to 17:31, on the build of `c4bfd77`: booking, takeover, wrong pincode, discount then return, abuse, STOP, refresh and double click | Customer side: 14 steps passed, 1 failed (no desk contact details in the polite close). Screenshots `evidence/e2e-*` |

**26 December 2026, evening** (deployed `8715d0e`, spare sandbox keys, TMS read after each; at most 9 AI calls)
| Test | Result |
|---|---|
| Booking, then "what time?" and "thanks" | PASS: one booking, one reply to "thanks", no question |
| New address in another city, then a day | PASS: city read back and saved; one booking |
| Address and "tomorrow evening" in one message | PASS: both done in order, each with its own yes |
| Opt-out without the word STOP; "stop wasting my time" | PASS: opted out then silence; the second was not opted out |
| Plain booking through the evaluation endpoint | PASS: in the TMS on the first read after the reply |
| Returned shipment | PASS: nothing booked |
| Desk "Check TMS again" on a normal case | PASS: refused, nothing changed |
| Brand filter; inbox and case page on a desktop | PASS; phone width was checked on a local build only |

**26 December 2026, night** (deployed `740ee6b`, confirmed by `/healthz`; spare sandbox key, TMS read after each; at most 4 AI calls)
| Test | Result |
|---|---|
| Evaluation endpoints: booking with a follow-up question | PASS: one booking; the follow-up restated it |
| Address change, online payment, return | PASS: one change each in the TMS, each only after a yes |
| STOP, then another message | PASS: opted out, then silence |
| Desk: take over, a customer message, hand back | PASS: the agent stayed silent while the desk held the case |
| Repository, linked documents and pictures, signed out | PASS |
| New failure with no desk page open and no calls from us (only the pinger) | PASS: created 22:25:00, messaged 22:32:09 IST, 7 minutes. One trial |

Offline, without any model (27 December): 774 tests pass; gold set 237 of 274 and hard set 31 of 60, with no wrong write.
The live results above are for the commits named with them; `/healthz` shows what is deployed now. Never seen live: the
last-24-hours-first order, the limit of 10 places for older failures, and "Release".

The expired-booking rule of `c4bfd77` is tested against a simulated TMS only. Also not tested live: a desk screen
showing an unanswered write, and an expired desk session.

## Run the checks again
    uv run pytest
    uv run python docs/architecture/checks/check_docs.py
    uv run python docs/architecture/checks/check_schema.py <url of an empty database>
    uv run python scripts/eval_live.py [--url https://...]   # real model and sandbox
    uv run python scripts/eval_hard.py                        # real model

GitHub Actions runs the offline tests on every push, with no secrets. The private sample file is not in the
repository, so its tests are skipped there. `/healthz` shows the deployed commit.
