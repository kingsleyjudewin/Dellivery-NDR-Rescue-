# Five-minute demo

**Before:** open the live `/desk` (or locally `uv run python scripts/seed_demo.py --serve`) signed in; a second
window for the customer; screenshots from `screenshots/` open as the last resort. Call `/ping` a minute early so a
sleeping free service has woken. All data shown is test data.

| Time | Show | Say | If it fails |
|---|---|---|---|
| 0:00 | Inbox: Needs you, then the four numbers | Second attempts first; "rescue booked" is not "delivered" | Screenshot `inbox-desktop.png` |
| 0:45 | A booked case: conversation, shipment, write status, timeline | Nothing was written until the customer said yes | Screenshot `case-booked-desktop.png` |
| 1:30 | From a waiting case, "Open the customer chat page"; type `kal shaam ko aa jao`, then `haan` | Hinglish in, a full date back, then "booked" only after the TMS accepts | The evaluation API with `curl` (below); if the model is slow, the word list answers |
| 2:45 | Desk case updates by itself; **Take over** another waiting case; send one line; type as the customer | The agent stays silent once a person owns the case | Screenshot `case-needs-you-desktop.png` |
| 3:45 | As the customer in another waiting case, type `STOP`, then anything | One confirmation, then silence; no model involved | Show an "Opted out" case in Closed |
| 4:15 | Results page | Counts below 30, the cost estimate and what it leaves out | Screenshot `results-desktop-full.png` |
| 4:40 | `NOTE.md`: what is not done | No phone channel yet; no delivery status | |

Waiting cases get used up. Seed again, or create a new sandbox NDR and use the evaluation API:

    curl -s $URL/api/eval/conversations -d '{"awb":"<AWB>","tms_api_key":"<a sandbox key>"}'
    curl -s $URL/api/eval/conversations/<id>/messages -d '{"text":"tomorrow evening"}'
    curl -s $URL/api/eval/conversations/<id>/messages -d '{"text":"yes"}'
