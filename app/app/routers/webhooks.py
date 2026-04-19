"""
Webhook endpoints — receives alerts from Alertmanager and events from NetBox.
"""

import hashlib
import hmac
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import RawAlert, AssetCache
from app.schemas import AlertmanagerWebhook
from app.services.event_processor import process_alertmanager_webhook
from app.services.netbox_sync import sync_assets

logger = logging.getLogger(__name__)
settings = get_settings()

router = APIRouter(prefix="/hooks", tags=["webhooks"])


@router.post("/alertmanager")
async def receive_alertmanager_webhook(
    request: Request,
    payload: AlertmanagerWebhook,
    authorization: str = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """
    Receive Alertmanager webhook notifications.
    Validates shared secret, then processes alerts.
    """
    # Validate shared secret
    if settings.ALERTMANAGER_WEBHOOK_SECRET:
        expected = f"Bearer {settings.ALERTMANAGER_WEBHOOK_SECRET}"
        if authorization != expected:
            # Also accept plain token format
            if authorization != settings.ALERTMANAGER_WEBHOOK_SECRET:
                raise HTTPException(status_code=401, detail="Invalid webhook secret")

    logger.info(
        "Received Alertmanager webhook: status=%s, alerts=%d",
        payload.status,
        len(payload.alerts),
    )

    results = await process_alertmanager_webhook(db, payload)

    return {
        "status": "ok",
        "processed": len(results),
        "results": results,
    }


@router.post("/netbox/event")
async def receive_netbox_event(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    """
    Receive NetBox Event Rules webhook for asset changes.
    Triggers a targeted re-sync of the changed device.
    """
    body = await request.json()
    logger.info("Received NetBox event: %s", body.get("event", "unknown"))

    # Store as raw alert for audit
    raw = RawAlert(
        source="netbox",
        source_event_id=str(body.get("data", {}).get("id", "")),
        payload_json=body,
    )
    db.add(raw)
    await db.commit()

    # Trigger full sync (for simplicity — production would do targeted sync)
    summary = await sync_assets(db)

    return {
        "status": "ok",
        "sync_summary": summary,
    }
