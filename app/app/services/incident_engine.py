"""
Incident Engine — aggregates normalized events into incidents
based on configurable rules.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import select, and_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import NormalizedEvent, Incident, IncidentEventMap, AssetCache

logger = logging.getLogger(__name__)

# Configuration
MERGE_WINDOW_MINUTES = 5
SUPPRESSION_WINDOW_MINUTES = 5
AGGREGATION_WINDOW_MINUTES = 5
ASSET_CHANGE_WINDOW_MINUTES = 10


async def process_event_for_incident(db: AsyncSession, event: NormalizedEvent) -> Incident:
    """
    Process a normalized event and either:
    1. Merge into an existing incident (same device + same alert_class within window)
    2. Create a new incident
    3. Suppress if an InstanceDown is active for the same device
    """
    if event.status != "firing":
        return None

    # Rule 2: InstanceDown suppresses resource alerts on same device
    if event.alert_class == "resource" and event.device:
        suppressed = await _check_instance_down_suppression(db, event)
        if suppressed:
            logger.info("Event %s suppressed by InstanceDown for device %s", event.event_name, event.device)
            return None

    # Rule 1: Same device + same alert_class within merge window → merge
    existing = await _find_mergeable_incident(db, event)
    if existing:
        # Merge into existing incident
        mapping = IncidentEventMap(
            incident_id=existing.id,
            event_id=event.id,
            relation_type="primary",
        )
        db.add(mapping)
        existing.last_seen = datetime.utcnow()
        # Escalate severity if needed
        if _severity_rank(event.severity) > _severity_rank(existing.severity):
            existing.severity = event.severity
        logger.info("Merged event %s into incident %s", event.event_name, existing.incident_no)
        return existing

    # Rule 3: Same rack + multiple critical events → aggregate
    if event.severity == "critical" and event.rack:
        rack_incident = await _check_rack_aggregation(db, event)
        if rack_incident:
            mapping = IncidentEventMap(
                incident_id=rack_incident.id,
                event_id=event.id,
                relation_type="primary",
            )
            db.add(mapping)
            rack_incident.last_seen = datetime.utcnow()
            logger.info("Aggregated event %s into rack incident %s", event.event_name, rack_incident.incident_no)
            return rack_incident

    # Rule 4: Check for recent asset changes
    change_related = await _check_asset_change_related(db, event)

    # Create new incident
    title = f"{event.event_name} on {event.device or 'unknown'}"

    # Generate incident_no (autoincrement manual for cross-DB compat)
    max_no_result = await db.execute(select(func.coalesce(func.max(Incident.incident_no), 0)))
    next_no = max_no_result.scalar() + 1

    incident = Incident(
        title=title,
        incident_no=next_no,
        root_ci=event.device,
        site=event.site,
        rack=event.rack,
        severity=event.severity,
        change_related=change_related,
        first_seen=event.first_seen,
        last_seen=datetime.utcnow(),
    )
    db.add(incident)
    await db.flush()

    # Create mapping
    mapping = IncidentEventMap(
        incident_id=incident.id,
        event_id=event.id,
        relation_type="primary",
    )
    db.add(mapping)

    logger.info("Created incident %s for event %s", incident.incident_no, event.event_name)
    return incident


async def _find_mergeable_incident(db: AsyncSession, event: NormalizedEvent) -> Incident | None:
    """Find an existing open incident for the same device+class within merge window."""
    cutoff = datetime.utcnow() - timedelta(minutes=MERGE_WINDOW_MINUTES)
    result = await db.execute(
        select(Incident).where(
            and_(
                Incident.root_ci == event.device,
                Incident.status == "open",
                Incident.last_seen >= cutoff,
            )
        ).order_by(Incident.last_seen.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def _check_instance_down_suppression(db: AsyncSession, event: NormalizedEvent) -> bool:
    """Check if there's an active InstanceDown incident for the same device."""
    cutoff = datetime.utcnow() - timedelta(minutes=SUPPRESSION_WINDOW_MINUTES)
    result = await db.execute(
        select(Incident).join(IncidentEventMap).join(NormalizedEvent).where(
            and_(
                Incident.root_ci == event.device,
                Incident.status == "open",
                Incident.last_seen >= cutoff,
                NormalizedEvent.event_name == "InstanceDown",
            )
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _check_rack_aggregation(db: AsyncSession, event: NormalizedEvent) -> Incident | None:
    """Check for existing rack-level incident with critical events."""
    if not event.rack:
        return None
    cutoff = datetime.utcnow() - timedelta(minutes=AGGREGATION_WINDOW_MINUTES)
    result = await db.execute(
        select(Incident).where(
            and_(
                Incident.rack == event.rack,
                Incident.status == "open",
                Incident.severity == "critical",
                Incident.last_seen >= cutoff,
            )
        ).limit(1)
    )
    return result.scalar_one_or_none()


async def _check_asset_change_related(db: AsyncSession, event: NormalizedEvent) -> bool:
    """Check if there was a recent asset change for the same device."""
    if not event.device:
        return False
    cutoff = datetime.utcnow() - timedelta(minutes=ASSET_CHANGE_WINDOW_MINUTES)
    result = await db.execute(
        select(AssetCache).where(
            and_(
                AssetCache.device_name == event.device,
                AssetCache.last_synced >= cutoff,
            )
        ).limit(1)
    )
    return result.scalar_one_or_none() is not None


def _severity_rank(severity: str) -> int:
    return {"critical": 3, "warning": 2, "info": 1}.get(severity, 0)


async def acknowledge_incident(db: AsyncSession, incident_id: str, notes: str = "") -> bool:
    """Acknowledge an incident."""
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()
    if incident and incident.status == "open":
        incident.status = "ack"
        incident.acknowledged_at = datetime.utcnow()
        if notes:
            incident.notes = (incident.notes + "\n" + notes).strip()
        return True
    return False


async def resolve_incident(db: AsyncSession, incident_id: str, notes: str = "") -> bool:
    """Resolve an incident."""
    result = await db.execute(select(Incident).where(Incident.id == incident_id))
    incident = result.scalar_one_or_none()
    if incident and incident.status != "resolved":
        incident.status = "resolved"
        incident.resolved_at = datetime.utcnow()
        if notes:
            incident.notes = (incident.notes + "\n" + notes).strip()
        return True
    return False
