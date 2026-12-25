"""The web application: startup, shutdown and the health check."""
from contextlib import asynccontextmanager
from uuid import uuid4

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.agent import replies  # noqa: F401  (loading checks the wording, so bad wording stops startup)
from app.config import load_settings
from app.db import apply_schema, open_pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    app.state.pool = await open_pool(settings.database_url)
    try:
        await apply_schema(app.state.pool)
        yield
    finally:
        await app.state.pool.close()


app = FastAPI(title="Dellivery Rescue", lifespan=lifespan)


@app.get("/healthz")
async def healthz(request: Request):
    try:
        async with request.app.state.pool.connection(timeout=3) as conn:
            await conn.execute("SELECT 1")
    except psycopg.Error:
        error = {"code": "database_unavailable", "message": "The database is not reachable.", "request_id": uuid4().hex}
        return JSONResponse({"error": error}, status_code=503)
    return {"ok": True, "worker_last_run": None}  # there is no worker yet
