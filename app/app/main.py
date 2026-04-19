"""
Unified Monitoring & Alerting Platform — FastAPI Application
Entry point for the business logic layer.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db, init_db
from app.models import Runbook
from app.schemas import HealthResponse
from app.routers import webhooks, incidents, runbooks, assets, discovery
from app.services.netbox_sync import sync_assets, generate_file_sd
from app.services.runbook_engine import run_runbooks_for_incident, execute_runbook

settings = get_settings()
logger = logging.getLogger(__name__)


# ── Background Tasks ────────────────────────────────────────────────────────

async def periodic_netbox_sync():
    """Periodically sync assets from NetBox and regenerate file_sd."""
    while True:
        try:
            from app.database import async_session
            async with async_session() as db:
                logger.info("Starting periodic NetBox sync...")
                summary = await sync_assets(db)
                logger.info("NetBox sync done: %s synced, %s errors", summary["synced"], len(summary.get("errors", [])))

                if summary["synced"] > 0:
                    count = await generate_file_sd(db)
                    logger.info("Regenerated file_sd with %d targets", count)
        except Exception as e:
            logger.exception("Periodic NetBox sync failed: %s", e)

        await asyncio.sleep(settings.NETBOX_SYNC_INTERVAL)


async def seed_default_runbooks():
    """Seed default runbooks if they don't exist."""
    from app.database import async_session
    async with async_session() as db:
        defaults = [
            {
                "name": "Service Restart",
                "description": "Restart a systemd service on the affected device",
                "trigger_class": "service",
                "script_path": "restart_service.sh",
                "auto_enabled": False,
                "approval_required": True,
                "cooldown_sec": 300,
                "max_retry": 1,
                "timeout_sec": 60,
            },
            {
                "name": "Diagnostic Collection",
                "description": "Collect system diagnostics: CPU, memory, disk, network, top processes",
                "trigger_class": "resource",
                "script_path": "collect_diagnostics.sh",
                "auto_enabled": True,
                "approval_required": False,
                "cooldown_sec": 600,
                "max_retry": 0,
                "timeout_sec": 120,
            },
            {
                "name": "Log Cleanup",
                "description": "Clean up old log files to free disk space",
                "trigger_class": "resource",
                "script_path": "cleanup_logs.sh",
                "auto_enabled": False,
                "approval_required": True,
                "cooldown_sec": 1800,
                "max_retry": 0,
                "timeout_sec": 300,
            },
        ]

        for rb_data in defaults:
            existing = await db.execute(
                select(Runbook).where(Runbook.name == rb_data["name"])
            )
            if not existing.scalar_one_or_none():
                runbook = Runbook(**rb_data)
                db.add(runbook)
                logger.info("Seeded default runbook: %s", rb_data["name"])

        await db.commit()


# ── App Lifecycle ────────────────────────────────────────────────────────────

background_tasks = []

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    # Startup
    logger.info("Initializing database...")
    await init_db()

    logger.info("Seeding default runbooks...")
    await seed_default_runbooks()

    # Start background sync task
    task = asyncio.create_task(periodic_netbox_sync())
    background_tasks.append(task)
    logger.info("Started periodic NetBox sync (interval: %ds)", settings.NETBOX_SYNC_INTERVAL)

    logger.info("Application ready")
    yield

    # Shutdown
    for task in background_tasks:
        task.cancel()
    logger.info("Application shutting down")


# ── FastAPI App ──────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description=(
        "Business logic layer for the Unified Monitoring & Alerting Platform. "
        "Handles asset sync, event normalization, incident management, "
        "and runbook automation."
    ),
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(webhooks.router)
app.include_router(incidents.router)
app.include_router(runbooks.router)
app.include_router(assets.router)
app.include_router(discovery.router)


# ── Root & Health ────────────────────────────────────────────────────────────

@app.get("/", tags=["root"])
async def root():
    return {
        "name": settings.APP_TITLE,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health", response_model=HealthResponse, tags=["root"])
async def health_check(db: AsyncSession = Depends(get_db)):
    """Health check endpoint."""
    db_status = "ok"
    redis_status = "ok"

    try:
        await db.execute(text("SELECT 1"))
    except Exception as e:
        db_status = f"error: {e}"

    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.REDIS_URL)
        await r.ping()
        await r.close()
    except Exception as e:
        redis_status = f"error: {e}"

    status = "healthy" if db_status == "ok" and redis_status == "ok" else "degraded"

    return HealthResponse(
        status=status,
        version=settings.APP_VERSION,
        timestamp=datetime.utcnow(),
        database=db_status,
        redis=redis_status,
    )
