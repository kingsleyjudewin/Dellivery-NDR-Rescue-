# Build log
What broke, why, and how it was fixed. Commit ids refer to this repository.

| When | What broke | Why | Fix | Commit |
|---|---|---|---|---|
| Phase 1 | On a Sunday, "today" was reported as a passed slot | The started-slot rule ran before the Sunday rule | Sunday rule wins; fixture `today-sunday` | 6b6bfc6 |
| Phase 1 | A stray "call" stayed in a parsed house line | Left behind after the phone number was removed | Treated as filler | 585df25 |
| Phase 1 | `check_docs.py` failed on the coverage table | Rows began with requirement ids, read as second definitions | Changed the table, not the check | bbd1057 |
| Phase 2, step 0 | "I am near the office, come tomorrow" was read as an address and "tomorrow" was lost | "near" is an address word | A day word with no house line or pincode is not an address | fb71d18 |
| Phase 2, step 0 | "30 December" looked like an address in address cases | Any digit meant address | A number beside a month or date word goes to the LLM | fb71d18 |
| Phase 2, step 0 | "Sunrise Gardens, Old Mill Compound" reached the LLM | Words missing from the list | More address words; commas with no cue stay local | fb71d18 |
| Phase 2, step 0 | "ok" after a closed case created desk work | Every unlisted message went to the desk | `acknowledge` intent repeats the outcome once | fb71d18 |
| Phase 2, step 6 | English and Hinglish addresses were answered in Hindi | Local messages kept the city's language | Common words set the language | 0d4c222 |
| Phase 2, step 6 | A Tamil "new address" lead-in was stored in the house line | Lead-ins known only in English | Stripped in all four languages | b53d091 |
| Phase 2, step 6 | Two live conversations ended `unclear` | The model missed the 6 s limit twice | 8 s then 15 s, and a word-matching backup | aa345ca |
| Phase 3, step 0 | STOP on one test NDR silenced every later one | All sandbox-created NDRs share one phone | Eval tenants block by AWB | aa345ca |
| Phase 3, step 0 | The backup refused "I had no cash. Can I pay online?" | Negation applied across sentences | Negation counts within its clause | b53d091 |
| Phase 4, step 0 | Live eval: an off-topic question was read as "today" | Both model tries timed out; the word list did not know "कैसा" | Fixed after the hard test's first score; not yet rechecked live | 5a56875 |
| Phase 4, step 0 | Live eval: a fraud complaint got "I didn't understand" | A comma with no known cue is treated as a possible address | Fixed after the hard test's first score; not yet rechecked live | 5a56875 |
| Phase 4, step 0 | Live eval: scenario 37 expected a phone-wide block on an eval tenant | The scenario predated the AWB scope | Scenario expects the next AWB to be contacted | de0c995 |
| Phase 4, step 1 | 20 conversations on one key left 7 bookings pending | Read-backs and writes shared 28 calls a minute | Writes get a reserve; the worker reads back | 785066d |
| Phase 4, step 2 | Hard set: a correction with a comma was lost and the old slot written | The comma made the sentence look like an address | Only short comma fragments stay local | 5a56875 |
| Phase 4, step 2 | Hard set: "pin hai" stayed in a house line | The pincode label was left behind | Label-only parts are dropped | 5a56875 |
| Phase 5 | Chat link tokens, which open a conversation, were in the access log | The path was logged as it was | Tokens are removed from log lines | d939b29 |
| Phase 5 | The hard test hung for an hour | Spent daily model quota: told to wait 16 hours, and the harness had no deadline | Every try has a deadline | 28286e6 |
| Phase 5 | Backup model: "not my order, bring it tomorrow" ended in a return | Labelled as a denial | A return that names a time is asked again | 97f128a |
| Phase 5 | 7 bookings in a burst still unsent at the last reply | The 50 s budget is shorter than the TMS's one-minute window | Budget 70 s; slowest reply 60 s | 97f128a |
| Live test, 26 Dec | 50 silent cases handed to the desk stopped all new contact | Desk-owned cases counted towards `MAX_OPEN_CASES` | Only the agent's cases count | 734a242 |
| Live test, 26 Dec | A saved booking could be sent after its date had passed | The worker resent saved writes without checking the date | An expired booking goes to the desk unsent | 26 Dec |
| Audit, 26 Dec | A returned shipment could still be booked | The shipment status was not checked | Refused, and the desk told | 08da95f |
| Audit, 26 Dec | A new address kept the old city | The city was never re-derived | Proposed from TMS or pincode, else asked, and read back | f722a0b, 89bcb29 |
| Audit, 26 Dec | Ways of saying "stop" were missed | A short word list | Patterns in four languages; unclear ones asked once | e6c9423 |
| Audit, 26 Dec | Names and places reached the model | Masking covered numbers and the full name only | Names masked; address-like text stays local (not complete) | bfbac5c |
| Live, 26 Dec | One or two brands could hold every place | Oldest first, across all brands | Brand holding fewest goes first | 8715d0e |
| 26 Dec | New NDRs waited until someone used the app | The idle worker did not read the TMS | Reads every 20 minutes; seen live, 7 minutes for one new NDR | ab821e9 |
| Review, 26 Dec | A Sunday without a slot got only "morning, afternoon or evening?" | The Sunday reason was given only with a slot | Said at once, with the next day; one test's expectation changed | 17862f8 |
| Review, 26 Dec | A 4 or 8 digit pincode was saved as the house line or landmark | Only 5 to 7 digits counted as a pincode | Refused and named; two tests now expect the extra sentence | 17862f8 |
| Review, 26 Dec | "give it to ramesh" and "at whitefield" reached the AI | Clue words were followed only before capitals | Masked after the clue in any case and three scripts | 6931af5 |
| Review, 27 Dec | The reviewer saw "Date: [number]" on a booked case | The phone-number mask also matched 2026-12-28 | A plain date is left as it is; test added | 112c32e |
| Review, 27 Dec | The Command Center was wider than a 390 px screen | Grid columns grew to fit their longest line | Columns may shrink; checked in Chrome | 112c32e |
| Review, 27 Dec | The judges' steps said to take over after booking, when the case is already closed | Written without walking the steps | Takeover comes before the yes; walked in two browser windows | ffd6dfd |
| Review, 27 Dec | The public login's chat page had no limit on AI use per order | Only requests per address were limited | 20 messages per order in 10 minutes; STOP and evaluation not limited | ffd6dfd |
| Review, 27 Dec | A chat link test failed on GitHub about 1 run in 256 | The altered link could equal the real one | The altered link always differs | 94586b6 |
| 26 Dec | The Docker image left out the new brand file | `.dockerignore` allows named paths only | Added; found by building the image before the push | 5470bc7 |
| Voice setup, 27 Dec | The first voice call did not work: it hung up | The reply field in the Sarvam tool was set up as plain text, so the agent got no reply to say | Set up as response fields and checked with Sarvam's test send | Sarvam setting, no commit |

Four fixtures changed their expected intent in step 0 (`*-mode-no-cue`): "garden" and "bagh" are now
address words, so those messages are read as a house line instead of `unclear`. Both stay local.

## Observed, not fixed

- 27 Dec 2026, voice test: "Right" was not understood as yes. The agent asked again and the case went to the desk;
  nothing was booked. "Right" is not in the yes list.
- 25 Dec 2026, model latency: with `gemini-3.1-flash-lite`, about 1 to 3 s typical, but 5 of 9 calls passed the 6 s limit in one run, and single calls took up to 19 s or answered 503. The cause is at the provider; the fallback is one retry, then a question to the customer.

