"""Live proof: send one booking, then send the very same write again, and count bookings.

Usage: uv run --env-file .env python scripts/live_repeat.py   (needs the local database)
"""
import asyncio
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

import psycopg

from app.agent.dates import IST
from app.db import apply_schema, open_pool
from app.tms.client import TmsClient, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer, create
from tms_lib import BASE, Sandbox, env_value, tenant_key


async def main():
    key = tenant_key("TMS_API_KEY")
    awb = Sandbox(key).retrying("POST", "/v1/sandbox/ndr", {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en",
                                                             "customer_name": "Test Customer"})["response"]["awb"]
    day = datetime.now(IST).date() + timedelta(days=1)
    day += timedelta(days=day.weekday() == 6)
    admin_url, name = env_value("DATABASE_URL"), f"live_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
    pool = await open_pool(psycopg.conninfo.make_conninfo(admin_url, dbname=name))
    try:
        await apply_schema(pool)
        async with pool.connection() as conn, conn.transaction():
            await conn.execute("INSERT INTO tenants(id,label) VALUES ('t','eval')")
            await conn.execute("INSERT INTO ndrs(tenant_id,ndr_id,awb,brand,reason_code,attempted_at,phone_hash)"
                               " VALUES ('t','1',%s,'B','CUSTOMER_NOT_REACHABLE',now(),'h')", (awb,))
            case_id = (await (await conn.execute("INSERT INTO cases(tenant_id,ndr_id,awb,language) VALUES ('t','1',%s,'en') RETURNING id", (awb,))).fetchone())[0]
            write_id = await create(conn, tenant_id="t", case_id=case_id, ndr_id="1", awb=awb, action="reattempt",
                                    body={"date": day.isoformat(), "slot": "evening"}, decision_no=1)
        async with new_http_client(BASE) as http:
            tms, writer = TmsClient(http, "t", key, Limiter()), Writer(pool)
            for round_ in (1, 2):
                result = await writer.run(tms, write_id, time.monotonic() + 40)
                shipment = await tms.get_shipment(awb, time.monotonic() + 40)
                booked = sum(e["event"] == "REATTEMPT_SCHEDULED" for e in shipment["timeline"])
                print(f"send {round_}: status={result.status} next_attempt={shipment['next_attempt']} bookings_on_timeline={booked}")
                async with pool.connection() as conn:  # pretend the answer was lost, so the same write goes again
                    await conn.execute("UPDATE tms_writes SET status='unknown'")
    finally:
        await pool.close()
        with psycopg.connect(admin_url, autocommit=True) as admin:
            admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


asyncio.run(main())
