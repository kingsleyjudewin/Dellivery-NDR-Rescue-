"""The web application: startup, shutdown, wiring and the health check."""
from contextlib import asynccontextmanager
from datetime import datetime
from functools import partial

import httpx
import psycopg
from fastapi import FastAPI, Request

from app import logs
from app.agent import replies  # noqa: F401  (loading checks the wording, so bad wording stops startup)
from app.agent import understand
from app.agent.dates import IST
from app.api import eval as eval_api
from app.cases import store
from app.cases.service import Service
from app.config import Settings, load_settings
from app.crypto import Crypto
from app.db import apply_schema, open_pool
from app.tms.client import TmsClient, TmsKeyRefused, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer

REQUESTS_PER_MINUTE = 60  # per caller of the evaluation endpoints


def build_service(settings: Settings, pool, tms_http: httpx.AsyncClient, llm_http: httpx.AsyncClient) -> Service:
    crypto = Crypto(settings.encryption_key, settings.pii_pepper)
    limiter = Limiter()

    async def tms_for(tenant_id: str) -> TmsClient:
        encrypted = await store.use_tenant_key(pool, tenant_id)
        if encrypted is None:
            raise TmsKeyRefused()
        key = crypto.decrypt(encrypted)
        logs.hide(key)
        return TmsClient(tms_http, tenant_id, key, limiter)

    call = partial(understand.call_model, llm_http, settings.llm_api_key, settings.llm_model)
    return Service(pool, crypto, Writer(pool, settings.tms_keys_dedupe), tms_for,
                   partial(understand.understand, pool, call, settings.llm_model),
                   lambda: datetime.now(IST), settings.desk_contact)


def create_app(tms_transport=None, llm_transport=None) -> FastAPI:
    """The transports are only replaced by tests."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = load_settings()
        logs.setup()
        for secret in (settings.llm_api_key, settings.encryption_key, settings.pii_pepper):
            logs.hide(secret)
        pool = await open_pool(settings.database_url)
        try:
            await apply_schema(pool)
            async with new_http_client(settings.tms_base_url, tms_transport) as tms_http, \
                    httpx.AsyncClient(timeout=20, transport=llm_transport) as llm_http:
                app.state.pool, app.state.settings = pool, settings
                app.state.service = build_service(settings, pool, tms_http, llm_http)
                app.state.visitors = Limiter(limit=REQUESTS_PER_MINUTE)
                yield
        finally:
            await pool.close()

    app = FastAPI(title="Dellivery Rescue", lifespan=lifespan)
    app.include_router(eval_api.router)

    @app.exception_handler(eval_api.Refused)
    async def refused(_request: Request, error: eval_api.Refused):
        return eval_api.error_response(error.status, error.code, error.message)

    @app.exception_handler(psycopg.OperationalError)
    async def database_down(_request: Request, _error):
        return eval_api.error_response(503, "database_unavailable", "The database is not reachable.")

    @app.exception_handler(Exception)
    async def failed(_request: Request, _error):
        return eval_api.error_response(500, "internal", "Something went wrong.")

    @app.get("/healthz")
    async def healthz(request: Request):
        try:
            async with request.app.state.pool.connection(timeout=3) as conn:
                await conn.execute("SELECT 1")
        except psycopg.Error:
            return eval_api.error_response(503, "database_unavailable", "The database is not reachable.")
        return {"ok": True, "worker_last_run": None}  # there is no worker yet

    return app


app = create_app()
