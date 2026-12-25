# Validation baseline

Run on the original documents, before the 25 Dec 2026 clarifications, against an empty PostgreSQL 16.15.

Note: in the takeover race the agent won 200 of 200, so that run never exercised a blocked reply.

## check_schema.py
```
PASS repeated NDR event is stored once
PASS second open case for one NDR is refused
PASS same NDR id under another TMS key is separate
PASS 20 simultaneous bookings leave exactly one
PASS no new booking while one is unknown
PASS no new booking while one is acknowledged
PASS no new booking while one is verified
PASS no new booking while one is manual_review
PASS a rejected booking can be corrected
PASS 20 simultaneous messages: one gets the lease
PASS an expired lease (crashed worker) can be taken
PASS 200 takeover races: no agent reply lands after takeover (agent won 200, desk won 0)
PASS two operators: only the first takeover wins
PASS a closed case needs an outcome
PASS a second reminder is refused
PASS timeline events cannot be edited
PASS a double-submitted chat message is refused
PASS opt-out survives deletion of all other data
PASS Q1 NDR by AWB uses ndrs_by_awb, 0.202 ms
PASS Q2 open cases uses cases_queue, 0.030 ms
PASS Q3 due reminders uses cases_due, 0.009 ms
PASS Q6 timeline uses events_by_case, 0.009 ms

22/22 passed
```
## check_docs.py
```
PASS stages: schema = API
PASS write status: schema = API
PASS actions: schema = API
PASS stages: schema = rules doc
PASS write status: schema = TMS doc
PASS stages: schema = diagram 10
PASS write status: schema = diagram 7
PASS eval contract paths
PASS eval request and response fields
PASS 32 replies exist in 4 languages
PASS same placeholders in every language
PASS scripts are right
PASS no offer in any English reply
PASS every index named in 03 exists
PASS every document named exists
PASS requirement ids are defined once and resolve
PASS 12 diagrams

0 problems
```
