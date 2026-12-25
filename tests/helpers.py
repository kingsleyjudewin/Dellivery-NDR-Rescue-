"""Shared test setup: a database with the schema, and rows to hang writes on."""
import asyncio
from contextlib import asynccontextmanager

from app.db import apply_schema, open_pool
from app.tms.client import TmsClient, new_http_client
from app.tms.limiter import Limiter


async def no_sleep(_seconds):
    await asyncio.sleep(0)


@asynccontextmanager
async def database(url):
    pool = await open_pool(url)
    try:
        await apply_schema(pool)
        async with pool.connection() as conn:
            await conn.execute("INSERT INTO tenants(id, label) VALUES ('t', 'eval') ON CONFLICT DO NOTHING")
        yield pool
    finally:
        await pool.close()


@asynccontextmanager
async def tms_for(fake, key="test-key"):
    """A client that never really waits, so fault tests run fast."""
    async with new_http_client("http://tms.test", fake.transport()) as http:
        yield TmsClient(http, "t", key, Limiter(limit=10**6, sleep=no_sleep), sleep=no_sleep)


async def make_case(pool, number="1", awb="AWB1") -> str:
    async with pool.connection() as conn:
        await conn.execute("INSERT INTO ndrs(tenant_id, ndr_id, awb, brand, reason_code, attempted_at, phone_hash)"
                           " VALUES ('t', %s, %s, 'Plum', 'CUSTOMER_NOT_REACHABLE', now(), %s)", (number, awb, number))
        row = await (await conn.execute("INSERT INTO cases(tenant_id, ndr_id, awb, language) VALUES ('t', %s, %s, 'en')"
                                        " RETURNING id", (number, awb))).fetchone()
    return row[0]


async def query(pool, sql, args=()):
    async with pool.connection() as conn:
        return await (await conn.execute(sql, args)).fetchall()
