"""
Event processing service — receives webhooks, normalizes alerts,
and feeds them into the incident engine.
"""

import hashlib
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RawAlert, NormalizedEvent, AssetCache
from app.schemas import AlertmanagerWebhook
from app.services.incident_engine import process_event_for_incident

logger = logging.getLogger(__name__)


def _make_fingerprint(alert: dict) -> str:
    """Generate a stable fingerprint from alert labels."""
    labels = alert.get("labels", {})
    parts = [labels.get("alertname", ""), labels.get("instance", ""), labels.get("device", "")]
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


async def process_alertmanager_webhook(db: AsyncSession, payload: AlertmanagerWebhook) -> list[dict]:
    """
    Process an Alertmanager webhook payload.
    Returns list of processed event summaries.
    """
    results = []

    for alert in payload.alerts:
        try:
            # 1. Write raw alert
            raw = RawAlert(
                source="alertmanager",
                source_event_id=alert.get("fingerprint", ""),
                payload_json=alert,
            )
            db.add(raw)
            await db.flush()  # get raw.id

            # 2. Normalize
            labels = alert.get("labels", {})
            annotations = alert.get("annotations", {})
            status = alert.get("status", "firing")

            alert_class = labels.get("alert_class", "resource")
            severity = labels.get("severity", "warning")
            event_name = labels.get("alertname", "UnknownAlert")
            device = labels.get("device", "") or _extract_device_from_instance(labels.get("instance", ""))
            service = labels.get("service", "")
            site = labels.get("site", "")
            rack = labels.get("rack", "")

            fingerprint = _make_fingerprint(alert)

            # Check for existing event with same fingerprint
            result = await db.execute(
                select(NormalizedEvent).where(NormalizedEvent.fingerprint == fingerprint)
            )
            existing = result.scalar_one_or_none()

            if existing:
                # Update existing event
                existing.status = status
                existing.last_seen = datetime.utcnow()
                existing.annotations = annotations
                event = existing
            else:
                # Create new normalized event
                event = NormalizedEvent(
                    source="alertmanager",
                    event_name=event_name,
                    alert_class=alert_class,
                    severity=severity,
                    fingerprint=fingerprint,
                    device=device,
                    service=service,
                    site=site,
                    rack=rack,
                    status=status,
                    raw_ref=raw.id,
                    labels=labels,
                    annotations=annotations,
                    first_seen=_parse_time(alert.get("startsAt")),
                    last_seen=datetime.utcnow(),
                )
                db.add(event)

            await db.flush()

            # 3. Feed into incident engine
            if status == "firing":
                await process_event_for_incident(db, event)

            results.append({
                "fingerprint": fingerprint,
                "event_name": event_name,
                "severity": severity,
                "status": status,
                "device": device,
            })

        except Exception as e:
            logger.exception("Failed to process alert: %s", e)
            results.append({"error": str(e)})

    await db.commit()
    return results


async def resolve_by_fingerprint(db: AsyncSession, fingerprint: str) -> bool:
    """Mark an event as resolved by fingerprint."""
    result = await db.execute(
        select(NormalizedEvent).where(NormalizedEvent.fingerprint == fingerprint)
    )
    event = result.scalar_one_or_none()
    if event:
        event.status = "resolved"
        event.last_seen = datetime.utcnow()
        return True
    return False


def _extract_device_from_instance(instance: str) -> str:
    """Extract device name from instance address (host:port)."""
    if not instance:
        return ""
    return instance.split(":")[0]


def _parse_time(time_str: str | None) -> datetime:
    """Parse ISO timestamp from Alertmanager."""
    if not time_str:
        return datetime.utcnow()
    try:
        # Handle various formats
        cleaned = time_str.replace("Z", "+00:00")
        return datetime.fromisoformat(cleaned)
    except (ValueError, TypeError):
        return datetime.utcnow()
