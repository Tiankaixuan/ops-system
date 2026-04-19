"""
Incident management endpoints.
"""

import logging
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models import Incident, IncidentEventMap, NormalizedEvent
from app.schemas import (
    IncidentResponse,
    IncidentListResponse,
    IncidentAction,
    NormalizedEventResponse,
)
from app.services.incident_engine import acknowledge_incident, resolve_incident

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("")
async def list_incidents(
    status: Optional[str] = Query(None, description="Filter by status: open, ack, resolved"),
    severity: Optional[str] = Query(None, description="Filter by severity: critical, warning, info"),
    device: Optional[str] = Query(None, description="Filter by device name"),
    site: Optional[str] = Query(None, description="Filter by site"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List incidents with pagination and filters."""
    query = select(Incident)
    count_query = select(func.count(Incident.id))

    if status:
        query = query.where(Incident.status == status)
        count_query = count_query.where(Incident.status == status)
    if severity:
        query = query.where(Incident.severity == severity)
        count_query = count_query.where(Incident.severity == severity)
    if device:
        query = query.where(Incident.root_ci == device)
        count_query = count_query.where(Incident.root_ci == device)
    if site:
        query = query.where(Incident.site == site)
        count_query = count_query.where(Incident.site == site)

    # Get total count
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Get paginated results
    query = query.order_by(desc(Incident.last_seen))
    query = query.offset((page - 1) * page_size).limit(page_size)
    query = query.options(selectinload(Incident.event_mappings))

    result = await db.execute(query)
    incidents = result.scalars().all()

    items = []
    for inc in incidents:
        items.append(IncidentResponse(
            id=str(inc.id),
            incident_no=inc.incident_no,
            title=inc.title,
            root_ci=inc.root_ci,
            site=inc.site,
            rack=inc.rack,
            status=inc.status,
            severity=inc.severity,
            change_related=inc.change_related,
            first_seen=inc.first_seen,
            last_seen=inc.last_seen,
            resolved_at=inc.resolved_at,
            acknowledged_at=inc.acknowledged_at,
            notes=inc.notes or "",
            events=[],
        ))

    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.get("/{incident_id}")
async def get_incident(
    incident_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get incident details including associated events."""
    result = await db.execute(
        select(Incident)
        .where(Incident.id == incident_id)
        .options(
            selectinload(Incident.event_mappings).selectinload(IncidentEventMap.event),
            selectinload(Incident.runbook_executions),
        )
    )
    incident = result.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    events = []
    for mapping in incident.event_mappings:
        if mapping.event:
            events.append(NormalizedEventResponse(
                id=str(mapping.event.id),
                source=mapping.event.source,
                event_name=mapping.event.event_name,
                alert_class=mapping.event.alert_class,
                severity=mapping.event.severity,
                fingerprint=mapping.event.fingerprint,
                device=mapping.event.device,
                service=mapping.event.service,
                site=mapping.event.site,
                rack=mapping.event.rack,
                status=mapping.event.status,
                labels=mapping.event.labels,
                annotations=mapping.event.annotations,
                first_seen=mapping.event.first_seen,
                last_seen=mapping.event.last_seen,
            ))

    return IncidentResponse(
        id=str(incident.id),
        incident_no=incident.incident_no,
        title=incident.title,
        root_ci=incident.root_ci,
        site=incident.site,
        rack=incident.rack,
        status=incident.status,
        severity=incident.severity,
        change_related=incident.change_related,
        first_seen=incident.first_seen,
        last_seen=incident.last_seen,
        resolved_at=incident.resolved_at,
        acknowledged_at=incident.acknowledged_at,
        notes=incident.notes or "",
        events=events,
    )


@router.post("/{incident_id}/ack")
async def ack_incident(
    incident_id: str,
    body: IncidentAction = IncidentAction(),
    db: AsyncSession = Depends(get_db),
):
    """Acknowledge an incident."""
    success = await acknowledge_incident(db, incident_id, body.notes)
    if not success:
        raise HTTPException(status_code=404, detail="Incident not found or not in ackable state")
    await db.commit()
    return {"status": "ok", "message": "Incident acknowledged"}


@router.post("/{incident_id}/resolve")
async def resolve_inc(
    incident_id: str,
    body: IncidentAction = IncidentAction(),
    db: AsyncSession = Depends(get_db),
):
    """Resolve an incident."""
    success = await resolve_incident(db, incident_id, body.notes)
    if not success:
        raise HTTPException(status_code=404, detail="Incident not found or already resolved")
    await db.commit()
    return {"status": "ok", "message": "Incident resolved"}
