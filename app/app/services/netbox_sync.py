"""
NetBox asset synchronization service.
Periodically fetches device data from NetBox REST API and caches it locally.
"""

import json
import logging
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import AssetCache, TopologyEdge

logger = logging.getLogger(__name__)
settings = get_settings()

NETBOX_API_BASE = "/api"


async def sync_assets(db: AsyncSession) -> dict:
    """
    Pull devices from NetBox and upsert into asset_cache.
    Returns a summary dict with counts.
    """
    headers = {}
    if settings.NETBOX_TOKEN:
        headers["Authorization"] = f"Token {settings.NETBOX_TOKEN}"

    netbox_url = settings.NETBOX_URL.rstrip("/")
    summary = {"synced": 0, "created": 0, "updated": 0, "errors": []}

    try:
        async with httpx.AsyncClient(timeout=30.0, verify=False) as client:
            # Fetch all devices (paginated)
            url = f"{netbox_url}{NETBOX_API_BASE}/dcim/devices/?limit=200"
            while url:
                resp = await client.get(url, headers=headers)
                if resp.status_code != 200:
                    summary["errors"].append(f"NetBox returned {resp.status_code}")
                    logger.error("NetBox API error: %s %s", resp.status_code, resp.text[:200])
                    return summary

                data = resp.json()
                for device_data in data.get("results", []):
                    try:
                        await _upsert_device(db, device_data)
                        summary["synced"] += 1
                    except Exception as e:
                        summary["errors"].append(f"Device {device_data.get('name')}: {e}")
                        logger.exception("Failed to sync device %s", device_data.get("name"))

                url = data.get("next")
                if url:
                    # Make sure next URL uses the same base
                    url = url.replace("http://localhost", netbox_url) if "localhost" in url else url

            await db.commit()

    except httpx.ConnectError as e:
        summary["errors"].append(f"Cannot connect to NetBox: {e}")
        logger.error("Cannot connect to NetBox at %s: %s", netbox_url, e)
    except Exception as e:
        summary["errors"].append(f"Unexpected error: {e}")
        logger.exception("Unexpected error during NetBox sync")

    logger.info("NetBox sync complete: %s", summary)
    return summary


async def _upsert_device(db: AsyncSession, device_data: dict):
    """Upsert a single device into asset_cache."""
    netbox_id = device_data["id"]

    # Extract custom fields
    custom_fields = device_data.get("custom_fields", {}) or {}

    # Build cache record
    attrs = {
        "netbox_id": netbox_id,
        "device_name": device_data.get("name", ""),
        "device_role": (device_data.get("device_role") or {}).get("name", ""),
        "device_type": (device_data.get("device_type") or {}).get("model", ""),
        "site": (device_data.get("site") or {}).get("name", ""),
        "rack": (device_data.get("rack") or {}).get("name", ""),
        "position": device_data.get("position"),
        "primary_ip": (device_data.get("primary_ip") or {}).get("address", "").split("/")[0] if device_data.get("primary_ip") else None,
        "status": (device_data.get("status") or {}).get("value", "active"),
        "monitoring_enabled": bool(custom_fields.get("monitoring_enabled", True)),
        "criticality": str(custom_fields.get("criticality", "P3")),
        "owner_team": str(custom_fields.get("owner_team", "")),
        "service_name": str(custom_fields.get("service_name", "")),
        "env": str(custom_fields.get("env", "lab")),
        "runbook_id": str(custom_fields.get("runbook_id", "")) or None,
        "last_synced": datetime.utcnow(),
        "raw_json": device_data,
    }

    # Check if exists
    result = await db.execute(
        select(AssetCache).where(AssetCache.netbox_id == netbox_id)
    )
    existing = result.scalar_one_or_none()

    if existing:
        for key, value in attrs.items():
            setattr(existing, key, value)
    else:
        device = AssetCache(**attrs)
        db.add(device)


async def generate_file_sd(db: AsyncSession) -> int:
    """
    Generate Prometheus file_sd JSON from asset_cache where monitoring_enabled=True.
    Returns number of targets written.
    """
    result = await db.execute(
        select(AssetCache).where(
            AssetCache.monitoring_enabled == True,
            AssetCache.primary_ip.isnot(None),
        )
    )
    devices = result.scalars().all()

    targets = []
    for device in devices:
        if not device.primary_ip:
            continue
        targets.append({
            "targets": [f"{device.primary_ip}:9100"],
            "labels": {
                "device": device.device_name,
                "site": device.site or "unknown",
                "rack": device.rack or "",
                "service": device.service_name or "",
                "env": device.env or "lab",
                "owner": device.owner_team or "",
                "criticality": device.criticality or "P3",
            }
        })

    # Write to file_sd directory
    sd_dir = Path(settings.PROMETHEUS_FILE_SD_DIR)
    sd_dir.mkdir(parents=True, exist_ok=True)
    sd_file = sd_dir / "netbox_targets.json"

    with open(sd_file, "w") as f:
        json.dump(targets, f, indent=2)

    logger.info("Generated file_sd with %d targets at %s", len(targets), sd_file)
    return len(targets)
