"""FastAPI application, policy Q&A, read tools and separate approval workflow."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.audit import AuditedRoute, persist_audit
from app.history_routes import router as history_router
from app.agent_routes import router as agent_router
from app.approval_routes import router as approval_router
from app.config import get_settings
from app.model_runtime import MODEL_ID, cache, metrics
from app.policy_routes import router as policy_router
from app.policies.retrieval import get_policy_index
from app.routes import router as records_router
from app.tool_routes import router as tools_router


logger = logging.getLogger("uvicorn.error")


def warm_policy_index() -> None:
    """Exercise retrieval once before accepting requests; no DB or Gemini call."""
    index = get_policy_index()
    evidence = index.search("Enterprise restocking fee", as_of=datetime.now(timezone.utc).date())
    mode = evidence[0].retrieval_mode if evidence else "no_evidence"
    logger.info("Policy retrieval startup ready: %s", mode)


def create_app(*, audit_writer=None, warm_retrieval: bool = False) -> FastAPI:
    """Expose the API independently of the React build and working directory."""
    @asynccontextmanager
    async def lifespan(_app):
        # Warm only the real serving app. Unit tests can avoid loading model
        # weights. Missing vector artifacts fall back to canonical keyword RAG.
        if warm_retrieval:
            await run_in_threadpool(warm_policy_index)
        yield

    app = FastAPI(
        title="OpsLedger",
        description="Policy-grounded e-commerce support agent",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.audit_writer = audit_writer
    app.router.route_class = AuditedRoute

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        # Default validation errors echo input values, including forged pairs
        # and attacker-controlled keys. Publish only a stable sanitized code.
        return JSONResponse(status_code=422, content={"detail": "Invalid request fields or values.",
                                                      "code": "INVALID_REQUEST"})

    # General tool routes are read-only; the separate approval router owns writes.
    app.include_router(records_router)
    app.include_router(policy_router)
    app.include_router(tools_router)
    app.include_router(approval_router)
    # Chat may create preview metadata only; execution stays behind confirm.
    app.include_router(agent_router)
    app.include_router(history_router)

    @app.get("/api/observability/model", tags=["system"])
    def model_observability() -> JSONResponse:
        # Public demo exposes only worker aggregates, never individual traces,
        # input/output text or credentials. Disable this route in private deployments.
        settings = get_settings()
        if not settings.model_metrics_endpoint_enabled:
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        return JSONResponse(content={"model": MODEL_ID, "scope": "process_local_since_start",
            "cache_settings": {"ttl_seconds": settings.model_cache_ttl_seconds,
                               "max_entries": settings.model_cache_max_entries, "entries": cache.size()},
            "stages": metrics.snapshot()}, headers={"Cache-Control": "no-store"})

    @app.get("/health", tags=["system"])
    def health() -> dict[str, str]:
        # A liveness check only: no claim of DB or Gemini connectivity yet.
        return {"status": "ok", "service": "opsledger"}

    @app.get("/", include_in_schema=False)
    def home():
        return JSONResponse({"service": "opsledger", "docs": "/docs", "health": "/health"})

    return app


app = create_app(audit_writer=persist_audit, warm_retrieval=True)
