"""FastAPI application. Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .config import Settings, load_settings
from .db import Database, OperationalError
from .errors import ApiError, error_body
from .routers import admin, auth, facilities, operations, reservations
from .services.expiry import ExpiryJob
from .timeutil import iso, utcnow

API_PREFIX = "/api/v1"
log = logging.getLogger("parking")


def _field_name(loc) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "header")]
    return ".".join(parts) or "request"


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_request: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content=exc.body())

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError):
        fields = {}
        for err in exc.errors():
            fields.setdefault(_field_name(err.get("loc", ())), err.get("msg", "invalid value"))
        return JSONResponse(status_code=422,
                            content=error_body("VALIDATION_ERROR", "Some fields are invalid.", {"fields": fields}))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_request: Request, exc: StarletteHTTPException):
        code = {401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(
            exc.status_code, "HTTP_ERROR")
        return JSONResponse(status_code=exc.status_code, content=error_body(code, str(exc.detail)))

    @app.exception_handler(OperationalError)
    async def _db_down(_request: Request, exc: OperationalError):
        log.error("database unavailable: %s", exc)
        return JSONResponse(status_code=503,
                            content=error_body("DATABASE_UNAVAILABLE", "The service cannot reach its database. Try again."))

    @app.exception_handler(Exception)
    async def _unexpected(_request: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(status_code=500, content=error_body("INTERNAL_ERROR", "Unexpected server error."))


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = database or Database(settings.database_url)
        job = ExpiryJob(app.state.database, settings.expiry_interval_seconds)
        job.start()
        try:
            yield
        finally:
            job.stop()
            if database is None:
                app.state.database.close()

    app = FastAPI(title="Smart City Parking API (Project B)", version=__version__, lifespan=lifespan,
                  docs_url=f"{API_PREFIX}/docs", openapi_url=f"{API_PREFIX}/openapi.json")
    app.state.settings = settings
    app.add_middleware(GZipMiddleware, minimum_size=1000)   # N5: compressed responses
    register_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/health")
    def health(request: Request):
        try:
            with request.app.state.database.connection() as conn:
                conn.execute("SELECT 1").fetchone()
            db_state = "ok"
        except Exception:
            db_state = "error"
        body = {"status": "ok" if db_state == "ok" else "degraded", "db": db_state,
                "serverTime": iso(utcnow()), "version": __version__}
        return JSONResponse(status_code=200 if db_state == "ok" else 503, content=body)

    for router in (auth.router, facilities.router, reservations.router, operations.router, admin.router):
        api.include_router(router)
    app.include_router(api)
    return app


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = create_app()
