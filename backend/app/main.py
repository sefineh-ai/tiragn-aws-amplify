"""Tiragn API: FastAPI on AWS Lambda behind API Gateway (HTTP API). SRS section 6."""

from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import errors
from app.config import get_settings
from app.db import get_engine
from app.logging import configure_logging
from app.routers import admin, cases, me, messages, queue, radiologists, reports, tour, verify

configure_logging()
log = logging.getLogger("tiragn.api")
settings = get_settings()

app = FastAPI(
    title="Tiragn API",
    version="1.0.0",
    description="Teleradiology for Ethiopia: day coverage in Ethiopia, night coverage from the United States.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
errors.install(app)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in {settings.frontend_url, settings.auth_trusted_origin} if o],
    allow_origin_regex=r"https://([a-z0-9-]+--)?tiragn\.amplify\.app",
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["authorization", "content-type"],
    max_age=600,
)


@app.middleware("http")
async def access_log(request: Request, call_next):  # noqa: ANN001, ANN201
    """One structured line per request: method, route, status, latency. No bodies, no PII."""
    start = time.perf_counter()
    request_id = request.headers.get("x-amzn-requestid") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    response.headers["strict-transport-security"] = "max-age=63072000; includeSubDomains"  # FR-SEC-03
    response.headers["x-content-type-options"] = "nosniff"
    log.info(
        "request",
        extra={
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "ms": round((time.perf_counter() - start) * 1000, 1),
            "request_id": request_id,
        },
    )
    return response


api = "/api/v1"
for r in (
    me.router,
    radiologists.router,
    cases.router,
    queue.router,
    reports.router,
    messages.router,
    admin.router,
    tour.router,
    verify.router,
):
    app.include_router(r, prefix=api)


@app.get("/health", tags=["health"])
@app.get(f"{api}/health", tags=["health"])
def health() -> dict:
    """NFR-05: external health checks. Checks the database with a trivial query."""
    db_ok = True
    try:
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
    except Exception:  # noqa: BLE001
        db_ok = False
        log.warning("health: database unreachable")
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "environment": settings.environment}


def handler(event, context):  # noqa: ANN001, ANN201
    """AWS Lambda entry point."""
    from mangum import Mangum

    global _mangum
    try:
        return _mangum(event, context)
    except NameError:
        _mangum = Mangum(app, lifespan="off")
        return _mangum(event, context)
