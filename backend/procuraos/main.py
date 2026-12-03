"""ProcuraOS API.

Run from the repository root:

    uvicorn procuraos.main:app --reload --app-dir backend

The app is a modular monolith: one process, one database, one identity and
audit system. Modules are separated by package, not by network boundary.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from .core.config import get_settings
from .core.errors import ProcuraError
from .db.session import get_engine
from .models import Base
from .api.routers import (
    audit,
    auth,
    comparisons,
    documents,
    invoices,
    ledger,
    purchase_orders,
    quotations,
    requests,
    search,
    sourcing,
    suppliers,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    if settings.environment in ("dev", "test") and settings.is_sqlite:
        # Local convenience only. Production schema changes go through Alembic.
        Base.metadata.create_all(get_engine())
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ProcuraOS",
        version="0.1.0",
        description=(
            "Procurement intelligence: request, source, compare, approve, order, "
            "receive, reconcile. Humans approve; models only advise."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(ProcuraError)
    async def procura_error_handler(request: Request, exc: ProcuraError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.to_dict(),
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_failed",
                    "message": "the request body or parameters are invalid",
                    "details": {"errors": exc.errors()},
                },
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    for router in (
        auth.router,
        requests.router,
        search.router,
        suppliers.router,
        sourcing.router,
        quotations.router,
        comparisons.router,
        purchase_orders.router,
        invoices.router,
        ledger.router,
        audit.router,
        documents.router,
    ):
        app.include_router(router, prefix="/api/v1")

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "environment": settings.environment}

    return app


app = create_app()
