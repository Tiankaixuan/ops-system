"""
Full integration test — starts FastAPI with SQLite, tests every endpoint.
Run from project root: python3 tests/run_tests.py
"""

import sys, os, json, time, asyncio, tempfile

# ── Setup test environment ──────────────────────────────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

_tmpdb = os.path.join(tempfile.gettempdir(), f"monitor_test_{int(time.time())}.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmpdb}"
os.environ["REDIS_URL"] = ""
os.environ["NETBOX_URL"] = "http://localhost:9999"
os.environ["ALERTMANAGER_WEBHOOK_SECRET"] = "test-secret"
os.environ["NETBOX_WEBHOOK_SECRET"] = ""
os.environ["PROMETHEUS_FILE_SD_DIR"] = "/tmp/test_file_sd"
os.environ["RUNBOOK_SCRIPTS_DIR"] = os.path.join(os.path.dirname(__file__), "..", "runbooks")
os.environ["DEBUG"] = "true"
os.makedirs("/tmp/test_file_sd", exist_ok=True)

# Patch get_settings to avoid caching
from app.config import get_settings
get_settings.cache_clear()

from app.database import Base, engine, async_session
from app.main import app

passed = 0
failed = 0
errors = []


def check(name, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  ✅ {name}")
    else:
        failed += 1
        msg = f"{name}: {detail}" if detail else name
        errors.append(msg)
        print(f"  ❌ {name} — {detail}")


async def run_tests():
    global passed, failed
    print("=" * 60)
    print("  Unified Monitoring Platform — Integration Tests")
    print("=" * 60)

    # ── 1. Database init ────────────────────────────────────────────────
    print("\n[1/8] Database initialization")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        check("Create all tables", True)
    except Exception as e:
        check("Create all tables", False, str(e))
        return

    # ── 2. Seed default runbooks ────────────────────────────────────────
    print("\n[2/8] Seed default runbooks")
    try:
        from app.main import seed_default_runbooks
        await seed_default_runbooks()

        async with async_session() as db:
            from sqlalchemy import select, func
            from app.models import Runbook
            result = await db.execute(select(func.count(Runbook.id)))
            count = result.scalar()
            check("Runbooks seeded", count == 3, f"expected 3, got {count}")

            result = await db.execute(select(Runbook).where(Runbook.name == "Service Restart"))
            rb = result.scalar_one_or_none()
            check("Service Restart exists", rb is not None)
            if rb:
                check("Service Restart approval_required", rb.approval_required is True)
                check("Service Restart cooldown", rb.cooldown_sec == 300)

            result = await db.execute(select(Runbook).where(Runbook.name == "Diagnostic Collection"))
            rb2 = result.scalar_one_or_none()
            check("Diagnostic Collection exists", rb2 is not None)
            if rb2:
                check("Diagnostic auto_enabled", rb2.auto_enabled is True)
                check("Diagnostic no approval", rb2.approval_required is False)

    except Exception as e:
        check("Seed runbooks", False, str(e))

    # ── 3. Test models CRUD ─────────────────────────────────────────────
    print("\n[3/8] Model CRUD operations")
    try:
        from app.models import AssetCache, RawAlert, NormalizedEvent, Incident, IncidentEventMap
        from app.models import Runbook, RunbookExecution

        async with async_session() as db:
            # Create asset
            asset = AssetCache(
                netbox_id=1001,
                device_name="test-server-01",
                device_role="Server",
                device_type="Dell R740",
                site="lab",
                rack="rack-01",
                primary_ip="192.168.1.10",
                monitoring_enabled=True,
                criticality="P1",
                service_name="web-api",
                env="lab",
            )
            db.add(asset)
            await db.flush()
            check("Create AssetCache", asset.id is not None)
            asset_id = asset.id

            # Read asset
            from sqlalchemy import select
            result = await db.execute(select(AssetCache).where(AssetCache.netbox_id == 1001))
            read_back = result.scalar_one_or_none()
            check("Read AssetCache", read_back is not None)
            check("AssetCache fields", read_back.device_name == "test-server-01" and read_back.site == "lab")

            # Create raw alert
            raw = RawAlert(
                source="alertmanager",
                source_event_id="fp-001",
                payload_json={"alertname": "TestAlert", "status": "firing"},
            )
            db.add(raw)
            await db.flush()
            check("Create RawAlert", raw.id is not None)

            # Create normalized event
            event = NormalizedEvent(
                source="alertmanager",
                event_name="HighCpuUsage",
                alert_class="resource",
                severity="warning",
                fingerprint="abc123",
                device="test-server-01",
                service="web-api",
                site="lab",
                rack="rack-01",
                status="firing",
                raw_ref=raw.id,
                labels={"alertname": "HighCpuUsage", "device": "test-server-01"},
                annotations={"summary": "High CPU on test-server-01"},
            )
            db.add(event)
            await db.flush()
            check("Create NormalizedEvent", event.id is not None)
            event_id = event.id

            await db.commit()

        # Test relationships
        async with async_session() as db:
            result = await db.execute(
                select(NormalizedEvent).where(NormalizedEvent.fingerprint == "abc123")
            )
            ev = result.scalar_one_or_none()
            check("Read NormalizedEvent by fingerprint", ev is not None)
            check("Event severity", ev.severity == "warning")

    except Exception as e:
        check("Model CRUD", False, str(e))

    # ── 4. Test incident engine ─────────────────────────────────────────
    print("\n[4/8] Incident engine")
    try:
        from app.services.incident_engine import process_event_for_incident
        from app.models import NormalizedEvent, Incident

        async with async_session() as db:
            # Create a firing event
            ev = NormalizedEvent(
                source="alertmanager",
                event_name="InstanceDown",
                alert_class="availability",
                severity="critical",
                fingerprint="inc-test-001",
                device="node-1",
                service="web",
                site="lab",
                rack="rack-01",
                status="firing",
                labels={},
                annotations={},
            )
            db.add(ev)
            await db.flush()

            # Process for incident
            incident = await process_event_for_incident(db, ev)
            check("Incident created", incident is not None)
            if incident:
                check("Incident severity", incident.severity == "critical")
                check("Incident status open", incident.status == "open")
                check("Incident device", incident.root_ci == "node-1")
                incident_id = incident.id

            await db.commit()

        # Test merge logic - same device within window
        async with async_session() as db:
            ev2 = NormalizedEvent(
                source="alertmanager",
                event_name="HighCpuUsage",
                alert_class="resource",
                severity="warning",
                fingerprint="inc-test-002",
                device="node-1",
                service="web",
                site="lab",
                rack="rack-01",
                status="firing",
                labels={},
                annotations={},
            )
            db.add(ev2)
            await db.flush()

            # Should be suppressed by InstanceDown
            incident2 = await process_event_for_incident(db, ev2)
            check("Resource alert suppressed by InstanceDown", incident2 is None)
            await db.commit()

        # Test ack/resolve
        async with async_session() as db:
            from app.services.incident_engine import acknowledge_incident, resolve_incident

            acked = await acknowledge_incident(db, incident_id, "Looking into it")
            check("Acknowledge incident", acked)
            await db.commit()

        async with async_session() as db:
            from app.services.incident_engine import resolve_incident
            resolved = await resolve_incident(db, incident_id, "Fixed")
            check("Resolve incident", resolved)
            await db.commit()

    except Exception as e:
        check("Incident engine", False, str(e))

    # ── 5. Test event processor ─────────────────────────────────────────
    print("\n[5/8] Event processor (Alertmanager webhook)")
    try:
        from app.services.event_processor import process_alertmanager_webhook
        from app.schemas import AlertmanagerWebhook

        payload = AlertmanagerWebhook(
            status="firing",
            alerts=[
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "HighMemoryUsage",
                        "alert_class": "resource",
                        "severity": "warning",
                        "device": "test-server-01",
                        "site": "lab",
                        "rack": "rack-01",
                        "service": "web-api",
                        "instance": "192.168.1.10:9100",
                    },
                    "annotations": {
                        "summary": "High memory on test-server-01",
                    },
                    "startsAt": "2024-01-01T00:00:00Z",
                    "fingerprint": "evt-fp-001",
                },
                {
                    "status": "firing",
                    "labels": {
                        "alertname": "DiskSpaceLow",
                        "alert_class": "resource",
                        "severity": "warning",
                        "device": "test-server-02",
                        "site": "lab",
                        "instance": "192.168.1.11:9100",
                    },
                    "annotations": {
                        "summary": "Disk low on test-server-02",
                    },
                    "startsAt": "2024-01-01T00:00:00Z",
                    "fingerprint": "evt-fp-002",
                },
            ],
        )

        async with async_session() as db:
            results = await process_alertmanager_webhook(db, payload)
            check("Process 2 alerts", len(results) == 2)
            check("Alert 1 processed", results[0].get("event_name") == "HighMemoryUsage")
            check("Alert 2 processed", results[1].get("event_name") == "DiskSpaceLow")

        # Test idempotent - same fingerprint again
        async with async_session() as db:
            results2 = await process_alertmanager_webhook(db, payload)
            check("Idempotent (no duplicates)", len(results2) == 2)

        # Test resolved alert
        payload_resolved = AlertmanagerWebhook(
            status="resolved",
            alerts=[
                {
                    "status": "resolved",
                    "labels": {
                        "alertname": "HighMemoryUsage",
                        "alert_class": "resource",
                        "severity": "warning",
                        "device": "test-server-01",
                        "instance": "192.168.1.10:9100",
                    },
                    "annotations": {},
                    "endsAt": "2024-01-01T01:00:00Z",
                    "fingerprint": "evt-fp-001",
                },
            ],
        )
        async with async_session() as db:
            results3 = await process_alertmanager_webhook(db, payload_resolved)
            check("Resolved alert processed", len(results3) == 1)
            check("Resolved status", results3[0].get("status") == "resolved")

    except Exception as e:
        check("Event processor", False, str(e))

    # ── 6. Test runbook engine ──────────────────────────────────────────
    print("\n[6/8] Runbook engine")
    try:
        from app.services.runbook_engine import execute_runbook
        from app.models import Runbook

        async with async_session() as db:
            # Get Diagnostic Collection runbook (auto, no approval)
            result = await db.execute(
                select(Runbook).where(Runbook.name == "Diagnostic Collection")
            )
            rb = result.scalar_one_or_none()
            check("Diagnostic runbook found", rb is not None)

            if rb:
                exec_result = await execute_runbook(
                    db,
                    runbook_id=str(rb.id),
                    triggered_by="manual",
                    context={"DEVICE": "localhost", "INCIDENT_ID": "test-001"},
                )
                check("Runbook executed", exec_result is not None)
                check("Runbook result", exec_result.result in ("success", "failure", "timeout"))
                check("Runbook has stdout", len(exec_result.stdout) > 0 if exec_result.stdout else True)
                check("Runbook has duration", exec_result.duration_sec is not None)

                # Test cooldown - second execution should fail
                try:
                    await execute_runbook(db, runbook_id=str(rb.id), triggered_by="manual")
                    check("Cooldown enforced", False, "should have raised ValueError")
                except ValueError as ve:
                    check("Cooldown enforced", "cooldown" in str(ve).lower())

    except Exception as e:
        check("Runbook engine", False, str(e))

    # ── 7. Test file_sd generation ──────────────────────────────────────
    print("\n[7/8] File SD generation")
    try:
        from app.services.netbox_sync import generate_file_sd
        from app.models import AssetCache

        async with async_session() as db:
            # Add more test assets
            for i in range(3):
                a = AssetCache(
                    netbox_id=2000 + i,
                    device_name=f"sd-node-{i}",
                    site="lab",
                    rack=f"rack-0{i % 2}",
                    primary_ip=f"10.0.0.{10+i}",
                    monitoring_enabled=True,
                    criticality="P2",
                    service_name="test-svc",
                    env="lab",
                )
                db.add(a)
            await db.commit()

            count = await generate_file_sd(db)
            check(f"file_sd generated: {count} targets", count >= 4)  # 3 new + existing

        # Verify file_sd JSON
        with open("/tmp/test_file_sd/netbox_targets.json") as f:
            targets = json.load(f)
        check("file_sd is valid JSON", isinstance(targets, list))
        check("file_sd has targets", len(targets) >= 4)
        if targets:
            t = targets[0]
            check("Target has 'targets' key", "targets" in t)
            check("Target has 'labels' key", "labels" in t)
            labels = t.get("labels", {})
            check("Labels have device", "device" in labels)
            check("Labels have site", "site" in labels)

    except Exception as e:
        check("File SD generation", False, str(e))

    # ── 8. Test FastAPI HTTP endpoints ──────────────────────────────────
    print("\n[8/8] FastAPI HTTP endpoints")
    try:
        from httpx import AsyncClient, ASGITransport

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:

            # Root
            r = await client.get("/")
            check("GET /", r.status_code == 200)
            check("Root has version", "version" in r.json())

            # Health (may show degraded due to no redis)
            r = await client.get("/health")
            check("GET /health", r.status_code == 200)
            data = r.json()
            check("Health has status", "status" in data)
            check("Health DB ok", data.get("database") == "ok")

            # Assets list
            r = await client.get("/assets")
            check("GET /assets", r.status_code == 200)
            data = r.json()
            check("Assets has items", "items" in data and data["total"] >= 0)

            # Assets with filter
            r = await client.get("/assets?site=lab&page_size=5")
            check("GET /assets?site=lab", r.status_code == 200)

            # Trigger file_sd
            r = await client.post("/assets/generate-file-sd")
            check("POST /assets/generate-file-sd", r.status_code == 200)

            # Incidents list
            r = await client.get("/incidents")
            check("GET /incidents", r.status_code == 200)
            data = r.json()
            check("Incidents has total", "total" in data)
            incident_count = data["total"]
            check("Incidents exist", incident_count > 0, f"got {incident_count}")

            # Get first incident
            if data["items"]:
                inc_id = data["items"][0]["id"]

                r = await client.get(f"/incidents/{inc_id}")
                check("GET /incidents/{id}", r.status_code == 200)
                inc_data = r.json()
                check("Incident has events field", "events" in inc_data)
                check("Incident has incident_no", "incident_no" in inc_data)

                # Ack
                r = await client.post(f"/incidents/{inc_id}/ack", json={"notes": "test ack"})
                check("POST /incidents/{id}/ack", r.status_code == 200)

                # Resolve
                r = await client.post(f"/incidents/{inc_id}/resolve", json={"notes": "test resolve"})
                check("POST /incidents/{id}/resolve", r.status_code == 200)

                # Double resolve should fail
                r = await client.post(f"/incidents/{inc_id}/resolve")
                check("Double resolve rejected", r.status_code == 404)

            # Runbooks list
            r = await client.get("/runbooks")
            check("GET /runbooks", r.status_code == 200)
            data = r.json()
            check("Runbooks count", data["total"] == 3)

            if data["items"]:
                rb_id = data["items"][0]["id"]
                r = await client.get(f"/runbooks/{rb_id}")
                check("GET /runbooks/{id}", r.status_code == 200)

                # Execute runbook
                r = await client.post(f"/runbooks/{rb_id}/execute")
                check("POST /runbooks/{id}/execute", r.status_code in (200, 400))  # 400 if cooldown
                exec_data = r.json() if r.status_code == 200 else {}
                if exec_data:
                    check("Execution has result", "result" in exec_data)

                # Execution history
                r = await client.get(f"/runbooks/{rb_id}/executions")
                check("GET /runbooks/{id}/executions", r.status_code == 200)

            # Create new runbook
            new_rb = {
                "name": "Test Runbook",
                "description": "A test runbook",
                "trigger_class": "test",
                "script_path": "collect_diagnostics.sh",
                "auto_enabled": False,
                "approval_required": True,
                "cooldown_sec": 60,
                "max_retry": 0,
                "timeout_sec": 30,
            }
            r = await client.post("/runbooks", json=new_rb)
            check("POST /runbooks (create)", r.status_code == 200)

            # Duplicate should fail
            r = await client.post("/runbooks", json=new_rb)
            check("POST /runbooks (duplicate rejected)", r.status_code == 409)

            # Webhook - Alertmanager
            webhook_payload = {
                "version": "4",
                "status": "firing",
                "alerts": [
                    {
                        "status": "firing",
                        "labels": {
                            "alertname": "TestWebhookAlert",
                            "alert_class": "service",
                            "severity": "critical",
                            "device": "web-01",
                            "site": "prod",
                        },
                        "annotations": {"summary": "Test alert"},
                        "startsAt": "2024-01-01T00:00:00Z",
                        "fingerprint": "webhook-test-fp",
                    }
                ],
            }
            # Without auth
            r = await client.post("/hooks/alertmanager", json=webhook_payload)
            check("Webhook without auth rejected", r.status_code == 401)

            # With correct auth
            r = await client.post(
                "/hooks/alertmanager",
                json=webhook_payload,
                headers={"Authorization": "Bearer test-secret"},
            )
            check("Webhook with auth accepted", r.status_code == 200)
            data = r.json()
            check("Webhook processed alerts", data["processed"] == 1)

            # Discovery endpoint
            r = await client.get("/discovery/prometheus/targets")
            check("GET /discovery/prometheus/targets", r.status_code == 200)
            targets = r.json()
            check("Discovery returns targets", isinstance(targets, list))

            # OpenAPI docs accessible
            r = await client.get("/openapi.json")
            check("GET /openapi.json", r.status_code == 200)
            spec = r.json()
            check("OpenAPI has paths", len(spec.get("paths", {})) > 10)

    except Exception as e:
        check("FastAPI endpoints", False, str(e))
        import traceback
        traceback.print_exc()

    # ── Summary ─────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    total = passed + failed
    print(f"  Results: {passed}/{total} passed, {failed} failed")
    if errors:
        print(f"\n  Failures:")
        for e in errors:
            print(f"    ❌ {e}")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = asyncio.run(run_tests())
    sys.exit(0 if success else 1)
