"""
FlowMind AI - FastAPI Application Entry Point (Phase 3)
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, Request

load_dotenv()
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.api.routes import router as workflow_router
from backend.security.accounts import get_auth_mode, log_login_mode_startup_warnings


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager: seed initial completed demo audit records and workflows on startup."""
    log_login_mode_startup_warnings()
    try:
        from scripts.demo_seed import seed_demo_scenarios
        seed_demo_scenarios()
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("Failed to seed initial demo audit: %s", exc)
    yield


app = FastAPI(
    title="FlowMind AI - Enterprise Workflow Agent",
    description="Evidence-grounded, human-governed, auditable workflow AI agent for Customer Complaint Escalation.",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS: restrict to configured origins; default to localhost dev server only.
_cors_origins_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
_cors_origins = [o.strip() for o in _cors_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(workflow_router)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Attach standard browser hardening headers to all responses."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


class HealthResponse(BaseModel):
    status: str
    service: str = "FlowMind AI"
    version: str = "1.0.0"
    database: str  # "up" or "down"
    demo_mode: bool = False
    live_runs_enabled: bool = True
    auth_mode: str = "persona"


def _is_demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "false").strip().lower() == "true"


def _is_live_runs_enabled() -> bool:
    return os.getenv("DISABLE_LIVE_RUNS", "").strip().lower() != "true"


def _check_database() -> dict:
    """
    Attempt a lightweight connection to the PostgreSQL / pgvector database.
    Returns {"status": "up"} or {"status": "down", "error": "<reason>"}.
    """
    try:
        from backend.retrieval.store import _get_dsn
        import psycopg2
        conn = psycopg2.connect(_get_dsn())
        conn.close()
        return {"status": "up"}
    except Exception as exc:
        return {"status": "down", "error": str(exc)}


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check() -> HealthResponse:
    """
    System health check endpoint.

    Reports:
    - service status ("ok" or "degraded")
    - database connectivity ("up" or "down")
    - demo_mode status (bool)

    The frontend uses this to decide whether to show the
    "We can't reach the company knowledge base right now" banner
    and the demo accounts warning banner.
    """
    db_status = _check_database()
    overall_ok = db_status["status"] == "up"
    return HealthResponse(
        status="ok" if overall_ok else "degraded",
        service="FlowMind AI",
        version="1.0.0",
        database=db_status["status"],
        demo_mode=_is_demo_mode(),
        live_runs_enabled=_is_live_runs_enabled(),
        auth_mode=get_auth_mode(),
    )


# ----------------------------------------------------------------------
# Static Web UI Mount (Phase 4 Governance Console)
# ----------------------------------------------------------------------
from pathlib import Path
from fastapi.staticfiles import StaticFiles

_static_dir = Path(__file__).resolve().parent.parent / "static"
if _static_dir.exists():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")


