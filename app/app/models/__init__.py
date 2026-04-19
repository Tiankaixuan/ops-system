"""
SQLAlchemy ORM models — all platform tables.
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Integer, Boolean, Float, DateTime, JSON, ForeignKey, Enum as SAEnum,
    Index
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from app.database import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


class AssetCache(Base):
    """Cached device/asset data from NetBox."""
    __tablename__ = "asset_cache"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    netbox_id = Column(Integer, unique=True, nullable=False)
    device_name = Column(String(255), nullable=False, index=True)
    device_role = Column(String(100), default="")
    device_type = Column(String(100), default="")
    site = Column(String(100), default="", index=True)
    rack = Column(String(100), default="", index=True)
    position = Column(Integer, nullable=True)
    primary_ip = Column(String(64), nullable=True)
    status = Column(String(50), default="active")
    monitoring_enabled = Column(Boolean, default=True, index=True)

    # Custom fields
    criticality = Column(String(10), default="P3", index=True)
    owner_team = Column(String(100), default="")
    service_name = Column(String(100), default="", index=True)
    env = Column(String(50), default="lab", index=True)
    runbook_id = Column(String(255), nullable=True)

    # Metadata
    last_synced = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    raw_json = Column(JSON, nullable=True)

    # Relationships
    interfaces = relationship("TopologyEdge", foreign_keys="TopologyEdge.src_ci", back_populates="source_device")


class TopologyEdge(Base):
    """Network topology edges / parent-child relationships."""
    __tablename__ = "topology_edge"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    src_ci = Column(String(255), ForeignKey("asset_cache.device_name"), nullable=False, index=True)
    dst_ci = Column(String(255), nullable=False)
    edge_type = Column(String(50), default="cable")
    properties = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    source_device = relationship("AssetCache", foreign_keys=[src_ci], back_populates="interfaces")


class RawAlert(Base):
    """Raw alert payloads from Alertmanager or other sources."""
    __tablename__ = "raw_alert"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    source = Column(String(50), nullable=False, index=True)  # alertmanager, loki, manual
    source_event_id = Column(String(255), nullable=True)
    payload_json = Column(JSON, nullable=False)
    received_at = Column(DateTime, default=datetime.utcnow, index=True)

    # Relationships
    normalized_event = relationship("NormalizedEvent", back_populates="raw_alert", uselist=False)


class NormalizedEvent(Base):
    """Standardized event model."""
    __tablename__ = "normalized_event"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    source = Column(String(50), nullable=False, index=True)
    event_name = Column(String(255), nullable=False, index=True)
    alert_class = Column(String(50), nullable=False, index=True)  # resource, availability, service
    severity = Column(String(20), nullable=False, index=True)  # critical, warning, info
    fingerprint = Column(String(255), nullable=False, unique=True, index=True)
    device = Column(String(255), nullable=True, index=True)
    service = Column(String(100), nullable=True, index=True)
    site = Column(String(100), nullable=True)
    rack = Column(String(100), nullable=True)
    status = Column(String(20), default="firing", index=True)  # firing, resolved
    first_seen = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    raw_ref = Column(UUID(as_uuid=False), ForeignKey("raw_alert.id"), nullable=True)
    labels = Column(JSON, nullable=True)
    annotations = Column(JSON, nullable=True)

    # Relationships
    raw_alert = relationship("RawAlert", back_populates="normalized_event")
    incident_mappings = relationship("IncidentEventMap", back_populates="event")


class Incident(Base):
    """Aggregated incident entity."""
    __tablename__ = "incident"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    incident_no = Column(Integer, unique=True, nullable=False, index=True)
    title = Column(String(500), nullable=False)
    root_ci = Column(String(255), nullable=True, index=True)  # root device/service
    site = Column(String(100), nullable=True)
    rack = Column(String(100), nullable=True)
    status = Column(String(20), default="open", index=True)  # open, ack, resolved
    severity = Column(String(20), default="warning", index=True)
    change_related = Column(Boolean, default=False)
    first_seen = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    notes = Column(Text, default="")

    # Relationships
    event_mappings = relationship("IncidentEventMap", back_populates="incident")
    runbook_executions = relationship("RunbookExecution", back_populates="incident")


class IncidentEventMap(Base):
    """Mapping between incidents and events."""
    __tablename__ = "incident_event_map"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    incident_id = Column(UUID(as_uuid=False), ForeignKey("incident.id"), nullable=False, index=True)
    event_id = Column(UUID(as_uuid=False), ForeignKey("normalized_event.id"), nullable=False, index=True)
    relation_type = Column(String(50), default="primary")  # primary, symptom, related
    created_at = Column(DateTime, default=datetime.utcnow)

    incident = relationship("Incident", back_populates="event_mappings")
    event = relationship("NormalizedEvent", back_populates="incident_mappings")


class Runbook(Base):
    """Runbook metadata and configuration."""
    __tablename__ = "runbook"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False, unique=True)
    description = Column(Text, default="")
    trigger_class = Column(String(50), nullable=False, index=True)  # resource, availability, service
    script_path = Column(String(500), nullable=False)
    auto_enabled = Column(Boolean, default=False)
    approval_required = Column(Boolean, default=True)
    cooldown_sec = Column(Integer, default=300)
    max_retry = Column(Integer, default=1)
    timeout_sec = Column(Integer, default=120)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    executions = relationship("RunbookExecution", back_populates="runbook")


class RunbookExecution(Base):
    """Runbook execution history and results."""
    __tablename__ = "runbook_execution"

    id = Column(UUID(as_uuid=False), primary_key=True, default=generate_uuid)
    runbook_id = Column(UUID(as_uuid=False), ForeignKey("runbook.id"), nullable=False, index=True)
    incident_id = Column(UUID(as_uuid=False), ForeignKey("incident.id"), nullable=True, index=True)
    triggered_by = Column(String(50), default="auto")  # auto, manual
    result = Column(String(20), default="pending", index=True)  # pending, success, failure, timeout
    exit_code = Column(Integer, nullable=True)
    stdout = Column(Text, default="")
    stderr = Column(Text, default="")
    started_at = Column(DateTime, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
    duration_sec = Column(Float, nullable=True)
    error_message = Column(Text, default="")

    # Relationships
    runbook = relationship("Runbook", back_populates="executions")
    incident = relationship("Incident", back_populates="runbook_executions")


# Create useful indexes
Index("idx_normalized_event_device_status", NormalizedEvent.device, NormalizedEvent.status)
Index("idx_incident_status_severity", Incident.status, Incident.severity)
Index("idx_raw_alert_source_received", RawAlert.source, RawAlert.received_at)
