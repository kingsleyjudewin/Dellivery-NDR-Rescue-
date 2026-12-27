"""The web application: startup, shutdown, wiring and the health check."""
import asyncio
import hashlib
import os
from contextlib import asynccontextmanager
from datetime import datetime
from functools import partial

import httpx
import psycopg
from fastapi import FastAPI, Request

from app import logs, web
from app.agent import replies  # noqa: F401  (loading checks the wording, so bad wording stops startup)
from app.agent import understand
from app.agent.dates import IST
from app.api import chat as chat_api
from app.api import desk as desk_api
from app.api import eval as eval_api
from app.api import hooks as hooks_api
from app.api import voice as voice_api
from app.api.common import FailedLogins, Refused, error_response
from app.cases import store
from app.cases.desk import Desk
from app.cases.service import Service
from app.config import Settings, load_settings
from app.crypto import Crypto
from app.db import apply_schema, open_pool
from app.tms.client import TmsClient, TmsKeyRefused, new_http_client
from app.tms.limiter import Limiter
from app.tms.writer import Writer
from app.worker import Worker
from app.voice.heard import Heard

REQUESTS_PER_MINUTE = 60  # per caller of chat, voice turns and the webhook
EVAL_REQUESTS_PER_MINUTE = 600  # per caller of the evaluation endpoints: a test plays many conversations at once
LOGINS_PER_MINUTE = 10  # slows password guessing
QUIET_PATHS = ("/ping", "/healthz")  # monitors calling these do not wake the worker


def build_service(settings: Settings, pool, tms_http: httpx.AsyncClient, llm_http: httpx.AsyncClient) -> Service:
    crypto = Crypto(settings.encryption_key, settings.pii_pepper)
    limiter = Limiter()

    async def tms_for(tenant_id: str, background: bool = False) -> TmsClient:
        if settings.tms_api_key and tenant_id == key_hash(settings.tms_api_key):
            key = settings.tms_api_key
        else:
            encrypted = await store.use_tenant_key(pool, tenant_id)
            if encrypted is None:
                raise TmsKeyRefused()
            key = crypto.decrypt(encrypted)
        logs.hide(key)
        return TmsClient(tms_http, tenant_id, key, limiter, background=background)

    call = partial(understand.call_model, llm_http, settings.llm_api_key, settings.llm_model)
    second = None
    if settings.groq_api_key:
        groq = partial(understand.call_groq, llm_http, settings.groq_api_key, understand.GROQ_MODEL)
        second = partial(understand.understand, pool, groq, understand.GROQ_MODEL, timeouts=(8.0,))
    return Service(pool, crypto, Writer(pool, settings.tms_keys_dedupe, defer_read_back=settings.worker_enabled), tms_for,
                   partial(understand.understand, pool, call, settings.llm_model),
                   lambda: datetime.now(IST), settings.desk_contact, partial(tms_for, background=True), second)


def key_hash(key: str) -> str:
    """A tenant's id is the hash of its TMS key."""
    return hashlib.sha256(key.encode()).hexdigest()


def create_app(tms_transport=None, llm_transport=None) -> FastAPI:
    """The transports are only replaced by tests."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings = load_settings()
        logs.setup()
        for secret in (settings.llm_api_key, settings.groq_api_key, settings.encryption_key, settings.pii_pepper, settings.tms_api_key,
                       settings.desk_password, settings.cookie_secret, settings.hook_secret,
                       settings.sarvam_api_key, settings.voice_tool_token):
            if secret:
                logs.hide(secret)
        store.REMINDER_MINUTES = settings.reminder_minutes
        pool = await open_pool(settings.database_url)
        try:
            await apply_schema(pool)
            async with new_http_client(settings.tms_base_url, tms_transport) as tms_http, \
                    httpx.AsyncClient(timeout=20, transport=llm_transport) as llm_http:
                app.state.pool, app.state.settings = pool, settings
                app.state.service = build_service(settings, pool, tms_http, llm_http)
                app.state.visitors = Limiter(limit=EVAL_REQUESTS_PER_MINUTE)
                app.state.logins = Limiter(limit=LOGINS_PER_MINUTE)
                app.state.failed_logins = FailedLogins()
                app.state.chatters = Limiter(limit=REQUESTS_PER_MINUTE)
                app.state.voice_turns = Limiter(limit=REQUESTS_PER_MINUTE)
                app.state.voice_http = llm_http
                app.state.voice_heard = Heard()
                app.state.voice_tasks = set()  # turns still working after their reply was due
                app.state.chat_messages = chat_api.message_limiter()
                app.state.hinters = Limiter(limit=REQUESTS_PER_MINUTE)
                app.state.worker, app.state.desk, task = None, None, None
                if settings.tms_api_key:
                    await store.desk_tenant(pool, key_hash(settings.tms_api_key))
                    app.state.desk = Desk(app.state.service, key_hash(settings.tms_api_key))
                if settings.worker_enabled:
                    app.state.worker = Worker(app.state.service, settings, key_hash(settings.tms_api_key),
                                              app.state.service.now)
                    task = asyncio.create_task(app.state.worker.run())
                try:
                    yield
                finally:
                    if app.state.voice_tasks:  # let a booking in progress finish; the outbox covers a longer one
                        await asyncio.wait(app.state.voice_tasks, timeout=10)
                    if task:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
        finally:
            await pool.close()

    app = FastAPI(title="Dellivery Rescue", lifespan=lifespan)
    for router in (eval_api.router, desk_api.router, chat_api.router, hooks_api.router, voice_api.router):
        app.include_router(router)
    web.serve(app)

    @app.middleware("http")
    async def note_activity(request: Request, call_next):
        worker = getattr(request.app.state, "worker", None)
        if worker and request.url.path not in QUIET_PATHS:
            worker.touch()
        return await call_next(request)

    @app.exception_handler(Refused)
    async def refused(_request: Request, error: Refused):
        return error_response(error.status, error.code, error.message)

    @app.exception_handler(psycopg.OperationalError)
    async def database_down(_request: Request, _error):
        return error_response(503, "database_unavailable", "The database is not reachable.")

    @app.exception_handler(Exception)
    async def failed(_request: Request, _error):
        return error_response(500, "internal", "Something went wrong.")

    @app.api_route("/ping", methods=["GET", "HEAD"])
    async def ping():
        return {"ok": True}  # no database call: a free database may stay asleep

    @app.get("/healthz")
    async def healthz(request: Request):
        try:
            async with request.app.state.pool.connection(timeout=3) as conn:
                await conn.execute("SELECT 1")
        except psycopg.Error:
            return error_response(503, "database_unavailable", "The database is not reachable.")
        worker = request.app.state.worker
        return {"ok": True, "worker_last_run": worker and worker.last_run and worker.last_run.isoformat(),
                "commit": os.environ.get("RENDER_GIT_COMMIT") or None}

    return app


app = create_app()
