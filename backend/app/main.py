import logging
from contextlib import asynccontextmanager

import httpx
import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from app.api import academic, accounts, productivity
from app.auth.tokens import DEMO_USERS, TokenVerifier
from app.core.config import Settings
from app.core.errors import Problem, Retryable
from app.core.models import ErrorResponse, Health, Model
from app.database.store import Database
from app.integrations.service import Vault

LOGGER = logging.getLogger("nsu.api")
STATUS_MESSAGES = {
    400: "Review the request and try again.",
    401: "A valid application access token is required.",
    403: "Permission is required for this operation.",
    404: "The requested resource was not found.",
    409: "The resource state prevents this operation.",
    413: "The request exceeds the permitted size.",
    415: "Use a supported file type.",
    422: "The supplied values do not satisfy the request constraints.",
    429: "Retry after the applicable rate or usage limit.",
    502: "A provider returned an unusable response.",
    503: "A dependency is unavailable.",
}


def error(status, code, retry=None):
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else {}
    if retry:
        headers["Retry-After"] = str(retry)
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": STATUS_MESSAGES.get(status, "The request could not be completed.")},
        headers=headers,
    )


class Capabilities(Model):
    demo_auth: bool
    ai_provider: str
    google_sign_in: bool
    oauth_providers: list[str]
    rds3_mock: bool


class BodyLimit:
    def __init__(self, app, size):
        self.app, self.size = app, size

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        headers = dict(scope["headers"])
        claimed = headers.get(b"content-length", b"0")
        if not claimed.isdigit() or len(claimed) > 12 or int(claimed) > self.size:
            await error(413, "request_too_large")(scope, receive, send)
            return
        data = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            data.extend(message.get("body", b""))
            if len(data) > self.size:
                await error(413, "request_too_large")(scope, receive, send)
                return
            if not message.get("more_body"):
                break
        sent = False

        async def limited_receive():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(data), "more_body": False}

        await self.app(scope, limited_receive, send)


def create_app(settings=None, *, db=None, http=None):
    settings = settings or Settings()
    database = db or Database(settings.database_url.get_secret_value() if settings.database_url else None)

    @asynccontextmanager
    async def lifespan(app):
        database.open()
        app.state.http = http or httpx.Client(timeout=httpx.Timeout(8, connect=4), follow_redirects=False)
        logging.getLogger("httpx").setLevel(logging.WARNING)
        try:
            yield
        finally:
            if http is None:
                app.state.http.close()
            database.close()

    documented = {
        status: {"model": ErrorResponse, "description": message}
        for status, message in STATUS_MESSAGES.items()
    }
    app = FastAPI(
        title="NSU Everything API",
        version="1.0.0",
        lifespan=lifespan,
        description="Versioned backend for CSE327 Group 01. Date-only records retain their Dhaka date.",
    )
    app.state.db = database
    app.state.auth = TokenVerifier(settings)
    app.state.vault = Vault(settings.credential_keys)
    app.state.settings = settings
    app.add_middleware(BodyLimit, size=settings.upload_limit + 65536)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Retry-After"],
    )

    @app.exception_handler(Problem)
    async def known_problem(request: Request, exc: Problem):
        return error(exc.status, exc.code)

    @app.exception_handler(Retryable)
    async def retryable_problem(request: Request, exc: Retryable):
        return error(429 if "limit" in exc.code else 503, exc.code, retry=exc.delay or 15)

    @app.exception_handler(RequestValidationError)
    async def validation_problem(request: Request, exc: RequestValidationError):
        return error(422, "invalid_request")

    @app.exception_handler(HTTPException)
    async def http_problem(request: Request, exc: HTTPException):
        return error(exc.status_code, "http_error")

    @app.exception_handler(psycopg.Error)
    @app.exception_handler(PoolTimeout)
    async def database_problem(request: Request, exc: Exception):
        if isinstance(exc, psycopg.IntegrityError):
            return error(409, "record_conflict")
        LOGGER.warning("database request failed", extra={"error_type": type(exc).__name__})
        return error(503, "database_unavailable")

    @app.exception_handler(Exception)
    async def internal_problem(request: Request, exc: Exception):
        LOGGER.error("request failed", extra={"error_type": type(exc).__name__})
        return error(500, "internal_error")

    @app.get("/api/v1/capabilities", tags=["System"])
    def capabilities() -> Capabilities:
        providers = []
        if settings.gmail_client_id and settings.gmail_label_ids:
            providers.append("gmail")
        if settings.classroom_client_id:
            providers.append("classroom")
        if settings.canvas_client_id and settings.canvas_base_url:
            providers.append("canvas")
        return Capabilities(
            demo_auth=settings.demo_auth,
            ai_provider=settings.ai_provider,
            google_sign_in=bool(settings.supabase_url),
            oauth_providers=providers,
            rds3_mock=settings.rds3_mock_port is not None,
        )

    @app.get("/health", tags=["System"])
    def health() -> Health:
        return Health(status="ok")

    @app.get("/ready", tags=["System"], responses={503: documented[503]})
    def ready() -> Health:
        with database.scope(DEMO_USERS["demo-alice"]) as store:
            store.one("SELECT 1 AS ready FROM nsu.profiles WHERE owner_id=%s LIMIT 1", (store.owner,))
        return Health(status="ready")

    for router in (accounts.router, academic.router, productivity.router):
        app.include_router(router, prefix="/api/v1", responses=documented)
    return app


app = create_app()
