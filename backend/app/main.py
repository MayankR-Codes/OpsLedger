"""FastAPI application, policy Q&A, read tools and separate approval workflow."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agent_routes import router as agent_router
from app.approval_routes import router as approval_router
from app.config import get_settings
from app.model_runtime import MODEL_ID, cache, metrics
from app.policy_routes import router as policy_router
from app.routes import router as records_router
from app.tool_routes import router as tools_router


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public"
STATIC_DIR = FRONTEND_DIR / "static"


def create_app() -> FastAPI:
    settings = get_settings()
    local_ui = settings.serve_local_frontend and (FRONTEND_DIR / "index.html").is_file() and STATIC_DIR.is_dir()
    app = FastAPI(
        title="OpsLedger",
        description="Policy-grounded e-commerce support agent",
        version="0.1.0",
    )
    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        # Default validation errors echo input values, including forged pairs
        # and attacker-controlled keys. Publish only a stable sanitized code.
        return JSONResponse(status_code=422, content={"detail": "Invalid request fields or values.",
                                                      "code": "INVALID_REQUEST"})

    # Developer convenience only. Render can boot from backend/ alone, with
    # no sibling frontend checkout or static assets required.
    if local_ui:
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    # General tool routes are read-only; the separate approval router owns writes.
    app.include_router(records_router)
    app.include_router(policy_router)
    app.include_router(tools_router)
    app.include_router(approval_router)
    # Chat may create preview metadata only; execution stays behind confirm.
    app.include_router(agent_router)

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
        if local_ui:
            return FileResponse(FRONTEND_DIR / "index.html")
        return JSONResponse({"service": "opsledger", "docs": "/docs", "health": "/health"})

    return app


app = create_app()
