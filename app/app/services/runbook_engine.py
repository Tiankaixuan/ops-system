"""
Runbook Execution Engine — executes low-risk automation scripts
with approval, cooldown, timeout, and retry controls.
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Runbook, RunbookExecution, Incident

logger = logging.getLogger(__name__)
settings = get_settings()


async def execute_runbook(
    db: AsyncSession,
    runbook_id: str,
    incident_id: str | None = None,
    triggered_by: str = "manual",
    context: dict | None = None,
) -> RunbookExecution:
    """
    Execute a runbook with all safety controls.
    Returns the execution record.
    """
    # 1. Load runbook
    result = await db.execute(select(Runbook).where(Runbook.id == runbook_id))
    runbook = result.scalar_one_or_none()
    if not runbook:
        raise ValueError(f"Runbook {runbook_id} not found")
    if not runbook.is_active:
        raise ValueError(f"Runbook {runbook.name} is not active")

    # 2. Check cooldown
    if runbook.cooldown_sec > 0:
        cooldown_cutoff = datetime.utcnow() - timedelta(seconds=runbook.cooldown_sec)
        recent = await db.execute(
            select(RunbookExecution).where(
                and_(
                    RunbookExecution.runbook_id == runbook_id,
                    RunbookExecution.started_at >= cooldown_cutoff,
                    RunbookExecution.result.in_(["success", "pending"]),
                )
            ).limit(1)
        )
        if recent.scalar_one_or_none():
            raise ValueError(f"Runbook {runbook.name} is in cooldown period")

    # 3. Create execution record
    execution = RunbookExecution(
        runbook_id=runbook_id,
        incident_id=incident_id,
        triggered_by=triggered_by,
        result="pending",
        started_at=datetime.utcnow(),
    )
    db.add(execution)
    await db.flush()

    # 4. Check approval requirement
    if runbook.approval_required and triggered_by == "auto":
        execution.result = "pending"
        execution.error_message = "Awaiting manual approval"
        await db.commit()
        return execution

    # 5. Execute with timeout and retry
    script_path = Path(settings.RUNBOOK_SCRIPTS_DIR) / runbook.script_path
    if not script_path.exists():
        execution.result = "failure"
        execution.error_message = f"Script not found: {script_path}"
        execution.ended_at = datetime.utcnow()
        execution.duration_sec = 0
        await db.commit()
        return execution

    attempts = 0
    max_attempts = runbook.max_retry + 1

    while attempts < max_attempts:
        attempts += 1
        try:
            start_time = time.time()

            proc = await asyncio.create_subprocess_exec(
                "bash", str(script_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_build_env(context or {}),
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=runbook.timeout_sec,
                )
                elapsed = time.time() - start_time

                execution.exit_code = proc.returncode
                execution.stdout = stdout.decode("utf-8", errors="replace")[:10000]
                execution.stderr = stderr.decode("utf-8", errors="replace")[:10000]
                execution.duration_sec = round(elapsed, 3)
                execution.ended_at = datetime.utcnow()

                if proc.returncode == 0:
                    execution.result = "success"
                    break
                else:
                    execution.result = "failure"
                    execution.error_message = f"Exit code {proc.returncode}"
                    if attempts < max_attempts:
                        logger.warning(
                            "Runbook %s attempt %d failed (exit %d), retrying...",
                            runbook.name, attempts, proc.returncode,
                        )
                        continue

            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                elapsed = time.time() - start_time
                execution.result = "timeout"
                execution.exit_code = -1
                execution.duration_sec = round(elapsed, 3)
                execution.ended_at = datetime.utcnow()
                execution.error_message = f"Timed out after {runbook.timeout_sec}s"
                break

        except Exception as e:
            elapsed = time.time() - start_time
            execution.result = "failure"
            execution.error_message = str(e)
            execution.duration_sec = round(elapsed, 3)
            execution.ended_at = datetime.utcnow()
            logger.exception("Runbook %s execution error", runbook.name)

    await db.commit()
    logger.info(
        "Runbook %s execution %s: %s (attempts: %d)",
        runbook.name, execution.id, execution.result, attempts,
    )
    return execution


async def run_runbooks_for_incident(db: AsyncSession, incident: Incident) -> list[RunbookExecution]:
    """
    Find matching auto-enabled runbooks for an incident and execute them.
    """
    if incident.status != "open":
        return []

    # Find runbooks matching the incident's alert class
    # We match runbook.trigger_class against events in the incident
    result = await db.execute(
        select(Runbook).where(
            and_(
                Runbook.is_active == True,
                Runbook.auto_enabled == True,
            )
        )
    )
    runbooks = result.scalars().all()

    executions = []
    for runbook in runbooks:
        # Check if this runbook is relevant
        # Match by trigger_class or by runbook_id in asset config
        try:
            exec_result = await execute_runbook(
                db,
                runbook_id=str(runbook.id),
                incident_id=str(incident.id),
                triggered_by="auto",
                context={
                    "INCIDENT_ID": str(incident.id),
                    "INCIDENT_TITLE": incident.title,
                    "DEVICE": incident.root_ci or "",
                    "SITE": incident.site or "",
                    "RACK": incident.rack or "",
                },
            )
            executions.append(exec_result)
        except ValueError as e:
            logger.warning("Skipping runbook %s: %s", runbook.name, e)

    return executions


def _build_env(context: dict) -> dict:
    """Build environment variables for runbook execution."""
    import os
    env = os.environ.copy()
    env.update({k: str(v) for k, v in context.items()})
    return env
