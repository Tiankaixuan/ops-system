"""
Asset management endpoints.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AssetCache
from app.schemas import AssetCacheResponse
from app.services.netbox_sync import sync_assets, generate_file_sd

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/assets", tags=["assets"])


@router.get("")
async def list_assets(
    site: Optional[str] = Query(None),
    rack: Optional[str] = Query(None),
    monitoring_enabled: Optional[bool] = Query(None),
    env: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List cached assets with filters."""
    query = select(AssetCache)
    count_query = select(func.count(AssetCache.id))

    if site:
        query = query.where(AssetCache.site == site)
        count_query = count_query.where(AssetCache.site == site)
    if rack:
        query = query.where(AssetCache.rack == rack)
        count_query = count_query.where(AssetCache.rack == rack)
    if monitoring_enabled is not None:
        query = query.where(AssetCache.monitoring_enabled == monitoring_enabled)
        count_query = count_query.where(AssetCache.monitoring_enabled == monitoring_enabled)
    if env:
        query = query.where(AssetCache.env == env)
        count_query = count_query.where(AssetCache.env == env)

    total_result = await db.execute(count_query)
    total = total_result.scalar()

    query = query.order_by(AssetCache.device_name)
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    assets = result.scalars().all()

    items = [
        AssetCacheResponse(
            id=str(a.id),
            netbox_id=a.netbox_id,
            device_name=a.device_name,
            device_role=a.device_role,
            device_type=a.device_type,
            site=a.site,
            rack=a.rack,
            position=a.position,
            primary_ip=a.primary_ip,
            status=a.status,
            monitoring_enabled=a.monitoring_enabled,
            criticality=a.criticality,
            owner_team=a.owner_team,
            service_name=a.service_name,
            env=a.env,
            runbook_id=a.runbook_id,
            last_synced=a.last_synced,
        )
        for a in assets
    ]

    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.post("/sync")
async def trigger_sync(db: AsyncSession = Depends(get_db)):
    """Trigger a manual NetBox asset sync."""
    summary = await sync_assets(db)
    return {"status": "ok", "summary": summary}


@router.post("/generate-file-sd")
async def trigger_file_sd(db: AsyncSession = Depends(get_db)):
    """Regenerate Prometheus file_sd targets from asset cache."""
    count = await generate_file_sd(db)
    return {"status": "ok", "targets_generated": count}
