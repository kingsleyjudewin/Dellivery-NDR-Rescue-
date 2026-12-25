"""Run by test_writer.py: sends one write, and is killed while the TMS holds the answer."""
import asyncio
import sys
import time

from app.db import open_pool
from app.tms.client import TmsClient, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer


async def main(database_url, tms_url, write_id):
    pool = await open_pool(database_url)
    async with new_http_client(tms_url) as http:
        await Writer(pool).run(TmsClient(http, "t", "test-key", Limiter()), write_id, time.monotonic() + 30)


asyncio.run(main(*sys.argv[1:]))
