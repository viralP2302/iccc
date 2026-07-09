import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app import crud
from app.config import settings
from app.database import get_db, verify_database_connection
from app.mcp_server import mcp_http_app, mcp_session_manager
from app.scheduler import start_scheduler, stop_scheduler
from app.schemas import DashboardStatsResponse

from app.routers.agent import router as agent_router
from app.routers.app_reviews import router as app_reviews_router
from app.routers.audit import router as audit_router
from app.routers.cases import router as cases_router
from app.routers.cost import router as cost_router
from app.routers.dashboard import router as dashboard_intelligence_router
from app.routers.graph_users import router as graph_users_router
from app.routers.notifications import router as notifications_router
from app.routers.pricing import router as pricing_router
from app.routers.security_rules import router as security_rules_router
from app.routers.workflows import router as workflows_router
from app.tools import router as tools_router


logger = logging.getLogger(__name__)


def placeholder_router(prefix_name: str) -> APIRouter:
    router = APIRouter()

    @router.get("")
    def placeholder() -> dict[str, str]:
        return {"status": "ok", "module": prefix_name, "message": "Phase 0 placeholder"}

    return router


@asynccontextmanager
async def lifespan(app: FastAPI):
    last_error: Exception | None = None
    for _ in range(10):
        try:
            verify_database_connection()
            last_error = None
            break
        except Exception as exc:  # pragma: no cover - startup safety for Docker timing
            last_error = exc
            time.sleep(2)

    if last_error is not None:
        raise last_error

    try:
        await _check_openclaw_health()
    except Exception as exc:  # pragma: no cover - startup warning only
        logger.warning("OpenClaw health check warning: %s", exc)

    start_scheduler()
    async with mcp_session_manager.run():
        yield
    stop_scheduler()


app = FastAPI(
    title="IAM Governance Orchestrator API",
    version="0.1.0",
    lifespan=lifespan,
)

app.mount("/mcp", mcp_http_app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(settings.cors_origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _check_openclaw_health() -> dict[str, str]:
    base_url = settings.resolved_openclaw_base_url.rstrip("/")
    candidate_urls = [
        f"{base_url}/api/health",
        f"{base_url}/health",
        base_url,
    ]
    last_error = "unreachable"
    async with httpx.AsyncClient(timeout=3.0) as client:
        for url in candidate_urls:
            try:
                response = await client.get(url)
                if response.status_code < 500:
                    return {"status": "up", "checked_url": url}
                last_error = f"{url} returned {response.status_code}"
            except Exception as exc:
                last_error = f"{url}: {exc}"
    return {"status": "down", "checked_url": base_url, "detail": last_error}


@app.get("/health")
async def health() -> dict[str, object]:
    db_status = "ok"
    try:
        verify_database_connection()
    except Exception as exc:  # pragma: no cover - health safety
        db_status = f"error: {exc}"
    openclaw_status = await _check_openclaw_health()
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "db": db_status,
        "openclaw": "ok" if openclaw_status.get("status") == "up" else "unavailable",
        "openclaw_detail": openclaw_status,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/health")
async def api_health() -> dict[str, object]:
    return await health()


@app.get("/api/dashboard/stats", response_model=DashboardStatsResponse, tags=["dashboard"])
def dashboard_stats(db: Session = Depends(get_db)):
    return crud.get_dashboard_stats(db)


app.include_router(tools_router)
app.include_router(cases_router)
app.include_router(workflows_router)
app.include_router(graph_users_router)
app.include_router(notifications_router)
app.include_router(agent_router)
app.include_router(app_reviews_router, prefix="/api")
app.include_router(audit_router, prefix="/api")
app.include_router(cost_router)
app.include_router(dashboard_intelligence_router, prefix="/api")
app.include_router(pricing_router, prefix="/api")
app.include_router(security_rules_router, prefix="/api")
app.include_router(placeholder_router("orchestrator"), prefix="/api/orchestrator", tags=["orchestrator"])
app.include_router(
    placeholder_router("access-intelligence"),
    prefix="/api/access-intelligence",
    tags=["access-intelligence"],
)
