"""Connection pool, and the one-time schema setup."""
from pathlib import Path

from psycopg_pool import AsyncConnectionPool

SCHEMA = Path(__file__).parents[1] / "docs" / "architecture" / "schema.sql"
SCHEMA_LOCK = 727_001  # any fixed number; every instance of the app uses the same one


async def open_pool(url: str) -> AsyncConnectionPool:
    # A free database sleeps and drops its connections: keep none when idle, and test each before use.
    pool = AsyncConnectionPool(url, min_size=0, max_size=10, max_idle=60, open=False, kwargs={"autocommit": True},
                               check=AsyncConnectionPool.check_connection)
    await pool.open(wait=True, timeout=10)
    return pool


async def apply_schema(pool: AsyncConnectionPool) -> None:
    """Run schema.sql on an empty database. The lock stops two starting instances both running it."""
    async with pool.connection() as conn:
        await conn.execute("SELECT pg_advisory_lock(%s)", (SCHEMA_LOCK,))
        try:
            found = await (await conn.execute("SELECT to_regclass('public.cases')")).fetchone()
            if found[0] is None:
                await conn.execute(SCHEMA.read_text())  # the file has its own BEGIN and COMMIT
        finally:
            await conn.rollback()  # clears a half-run script; does nothing otherwise
            await conn.execute("SELECT pg_advisory_unlock(%s)", (SCHEMA_LOCK,))
