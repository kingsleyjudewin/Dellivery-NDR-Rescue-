# Five-minute demo

**Before:** open the live `/desk` (or locally `uv run python scripts/seed_demo.py --serve`) signed in; a second
window for the customer; screenshots open as the last resort (`docs/evidence/`, or the local `screenshots/` folder). Call `/ping` a minute early so a
sleeping free service has woken. All data shown is test data.

| Time | Show | Say | If it fails |
|---|---|---|---|
| 0:00 | Command Center: the figures, then Needs you; filter by one brand | All brands, recent failures first; "rescue booked" is not "delivered" | Screenshot `command-1440.png` |
| 0:45 | A booked case: conversation, shipment, write status, timeline | Nothing was written until the customer said yes | Screenshot `case-booked-1440.png` |
| 1:30 | From a waiting case, "Open the customer chat page"; type `kal shaam ko aa jao`, then `haan` | Hinglish in, a full date back, then "booked" only after the TMS accepts | The evaluation API with `curl` (below); if the model is slow, the word list answers |
| 2:45 | Desk case updates by itself; **Take over** another waiting case; send one line; type as the customer | The agent stays silent once a person owns the case | Screenshot `case-queued-1440.png` |
| 3:45 | As the customer in another waiting case, type `STOP`, then anything | One confirmation, then silence; no model involved | Show an "Opted out" case under Shipments, Closed |
| 4:15 | Analytics | Counts below 30, the cost estimate and what it leaves out | Screenshot `analytics-1440.png` |
| 4:40 | `NOTE.md`: what does not work yet | No real messages; booked is not delivered; some names can reach the AI | |

Waiting cases get used up. Seed again, or create a new sandbox NDR and use the evaluation API:

    curl -s $URL/api/eval/conversations -d '{"awb":"<AWB>","tms_api_key":"<a sandbox key>"}'
    curl -s $URL/api/eval/conversations/<id>/messages -d '{"text":"tomorrow evening"}'
    curl -s $URL/api/eval/conversations/<id>/messages -d '{"text":"yes"}'

## Try the evaluation endpoints
The two evaluation endpoints are open. Use a sandbox key of your own, so nothing is shared:

    TMS=https://d2fx6o52qv8n2b.cloudfront.net
    APP=https://dellivery-rescue.onrender.com
    curl -X POST $TMS/v1/sandbox/tenants -H 'content-type: application/json' -d '{"name":"try"}'   # gives api_key
    curl "$TMS/v1/ndr?status=open" -H "authorization: Bearer $KEY"                                # pick an awb
    curl -X POST $APP/api/eval/conversations -H 'content-type: application/json' \
         -d "{\"awb\":\"$AWB\",\"tms_api_key\":\"$KEY\"}"                                       # gives conversation_id
    curl -X POST $APP/api/eval/conversations/$ID/messages -H 'content-type: application/json' \
         -d '{"text":"kal shaam ko aa jao"}'
