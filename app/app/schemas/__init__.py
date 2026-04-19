"""
Pydantic schemas for request/response validation.
"""

from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field


# ── Asset Schemas ────────────────────────────────────────────────────────────

class AssetCacheBase(BaseModel):
    netbox_id: int
    device_name: str
    device_role: str = ""
    device_type: str = ""
    site: str = ""
    rack: str = ""
    position: Optional[int] = None
    primary_ip: Optional[str] = None
    status: str = "active"
    monitoring_enabled: bool = True
    criticality: str = "P3"
    owner_team: str = ""
    service_name: str = ""
    env: str = "lab"
    runbook_id: Optional[str] = None


class AssetCacheResponse(AssetCacheBase):
    id: str
    last_synced: Optional[datetime] = None

    class Config:
        from_attributes = True


# ── Alert / Event Schemas ───────────────────────────────────────────────────

class AlertmanagerWebhook(BaseModel):
    """Schema for Alertmanager webhook payload."""
    version: str = "4"
    groupKey: str = ""
    truncatedAlerts: int = 0
    status: str = "firing"
    receiver: str = ""
    groupLabels: dict = Field(default_factory=dict)
    commonLabels: dict = Field(default_factory=dict)
    commonAnnotations: dict = Field(default_factory=dict)
    externalURL: str = ""
    alerts: list[dict] = Field(default_factory=list)


class NormalizedEventBase(BaseModel):
    source: str
    event_name: str
    alert_class: str
    severity: str
    fingerprint: str
    device: Optional[str] = None
    service: Optional[str] = None
    site: Optional[str] = None
    rack: Optional[str] = None
    status: str = "firing"
    labels: Optional[dict] = None
    annotations: Optional[dict] = None


class NormalizedEventResponse(NormalizedEventBase):
    id: str
    first_seen: datetime
    last_seen: datetime

    class Config:
        from_attributes = True


# ── Incident Schemas ────────────────────────────────────────────────────────

class IncidentBase(BaseModel):
    title: str
    root_ci: Optional[str] = None
    site: Optional[str] = None
    rack: Optional[str] = None
    severity: str = "warning"
    change_related: bool = False
    notes: str = ""


class IncidentResponse(IncidentBase):
    id: str
    incident_no: int
    status: str
    first_seen: datetime
    last_seen: datetime
    resolved_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    events: list[NormalizedEventResponse] = Field(default_factory=list)

    class Config:
        from_attributes = True


class IncidentListResponse(BaseModel):
    total: int
    items: list[IncidentResponse]


class IncidentAction(BaseModel):
    notes: str = ""


# ── Runbook Schemas ─────────────────────────────────────────────────────────

class RunbookBase(BaseModel):
    name: str
    description: str = ""
    trigger_class: str
    script_path: str
    auto_enabled: bool = False
    approval_required: bool = True
    cooldown_sec: int = 300
    max_retry: int = 1
    timeout_sec: int = 120
    is_active: bool = True


class RunbookCreate(RunbookBase):
    pass


class RunbookResponse(RunbookBase):
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RunbookExecutionResponse(BaseModel):
    id: str
    runbook_id: str
    incident_id: Optional[str] = None
    triggered_by: str
    result: str
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    started_at: datetime
    ended_at: Optional[datetime] = None
    duration_sec: Optional[float] = None
    error_message: str = ""

    class Config:
        from_attributes = True


# ── Discovery / File SD ─────────────────────────────────────────────────────

class FileSDTarget(BaseModel):
    targets: list[str]
    labels: dict = Field(default_factory=dict)


class FileSDResponse(BaseModel):
    targets: list[FileSDTarget]


# ── Health ──────────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    version: str
    timestamp: datetime
    database: str
    redis: str
