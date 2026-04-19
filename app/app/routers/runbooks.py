"""
Runbook management and execution endpoints.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, desc, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Runbook, RunbookExecution, Incident
from app.schemas import (
    RunbookCreate,
    RunbookResponse,
    RunbookExecutionResponse,
)
from app.services.runbook_engine import execute_runbook

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/runbooks", tags=["runbooks"])


@router.get("")
async def list_runbooks(
    is_active: Optional[bool] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """List all runbooks."""
    query = select(Runbook)
    if is_active is not None:
        query = query.where(Runbook.is_active == is_active)
    query = query.order_by(Runbook.name)

    result = await db.execute(query)
    runbooks = result.scalars().all()

    return {
        "total": len(runbooks),
        "items": [
            RunbookResponse(
                id=str(rb.id),
                name=rb.name,
                description=rb.description or "",
                trigger_class=rb.trigger_class,
                script_path=rb.script_path,
                auto_enabled=rb.auto_enabled,
                approval_required=rb.approval_required,
                cooldown_sec=rb.cooldown_sec,
                max_retry=rb.max_retry,
                timeout_sec=rb.timeout_sec,
                is_active=rb.is_active,
                created_at=rb.created_at,
                updated_at=rb.updated_at,
            )
            for rb in runbooks
        ],
    }


@router.post("")
async def create_runbook(
    body: RunbookCreate,
    db: AsyncSession = Depends(get_db),
):
    """Create a new runbook."""
    # Check for duplicate name
    existing = await db.execute(select(Runbook).where(Runbook.name == body.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail=f"Runbook '{body.name}' already exists")

    runbook = Runbook(**body.model_dump())
    db.add(runbook)
    await db.flush()

    return RunbookResponse(
        id=str(runbook.id),
        name=runbook.name,
        description=runbook.description or "",
        trigger_class=runbook.trigger_class,
        script_path=runbook.script_path,
        auto_enabled=runbook.auto_enabled,
        approval_required=runbook.approval_required,
        cooldown_sec=runbook.cooldown_sec,
        max_retry=runbook.max_retry,
        timeout_sec=runbook.timeout_sec,
        is_active=runbook.is_active,
        created_at=runbook.created_at,
        updated_at=runbook.updated_at,
    )


@router.get("/{runbook_id}")
async def get_runbook(
    runbook_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get runbook details."""
    result = await db.execute(select(Runbook).where(Runbook.id == runbook_id))
    runbook = result.scalar_one_or_none()
    if not runbook:
        raise HTTPException(status_code=404, detail="Runbook not found")

    return RunbookResponse(
        id=str(runbook.id),
        name=runbook.name,
        description=runbook.description or "",
        trigger_class=runbook.trigger_class,
        script_path=runbook.script_path,
        auto_enabled=runbook.auto_enabled,
        approval_required=runbook.approval_required,
        cooldown_sec=runbook.cooldown_sec,
        max_retry=runbook.max_retry,
        timeout_sec=runbook.timeout_sec,
        is_active=runbook.is_active,
        created_at=runbook.created_at,
        updated_at=runbook.updated_at,
    )


@router.post("/{runbook_id}/execute")
async def trigger_runbook_execution(
    runbook_id: str,
    incident_id: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Manually execute a runbook."""
    context = {}
    if incident_id:
        result = await db.execute(select(Incident).where(Incident.id == incident_id))
        incident = result.scalar_one_or_none()
        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")
        context = {
            "INCIDENT_ID": str(incident.id),
            "INCIDENT_TITLE": incident.title,
            "DEVICE": incident.root_ci or "",
            "SITE": incident.site or "",
            "RACK": incident.rack or "",
        }

    try:
        execution = await execute_runbook(
            db,
            runbook_id=runbook_id,
            incident_id=incident_id,
            triggered_by="manual",
            context=context,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return RunbookExecutionResponse(
        id=str(execution.id),
        runbook_id=str(execution.runbook_id),
        incident_id=str(execution.incident_id) if execution.incident_id else None,
        triggered_by=execution.triggered_by,
        result=execution.result,
        exit_code=execution.exit_code,
        stdout=execution.stdout or "",
        stderr=execution.stderr or "",
        started_at=execution.started_at,
        ended_at=execution.ended_at,
        duration_sec=execution.duration_sec,
        error_message=execution.error_message or "",
    )


@router.get("/{runbook_id}/executions")
async def list_runbook_executions(
    runbook_id: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List execution history for a runbook."""
    query = (
        select(RunbookExecution)
        .where(RunbookExecution.runbook_id == runbook_id)
        .order_by(desc(RunbookExecution.started_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    result = await db.execute(query)
    executions = result.scalars().all()

    return {
        "total": len(executions),
        "items": [
            RunbookExecutionResponse(
                id=str(ex.id),
                runbook_id=str(ex.runbook_id),
                incident_id=str(ex.incident_id) if ex.incident_id else None,
                triggered_by=ex.triggered_by,
                result=ex.result,
                exit_code=ex.exit_code,
                stdout=ex.stdout or "",
                stderr=ex.stderr or "",
                started_at=ex.started_at,
                ended_at=ex.ended_at,
                duration_sec=ex.duration_sec,
                error_message=ex.error_message or "",
            )
            for ex in executions
        ],
    }
