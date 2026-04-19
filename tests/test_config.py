"""
Test configuration — uses SQLite, no Redis required.
Overrides settings for standalone testing without Docker.
"""

import os
import tempfile

# Override environment before importing anything
_tmpdb = os.path.join(tempfile.gettempdir(), "monitor_test.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmpdb}"
os.environ["REDIS_URL"] = ""  # disable redis
os.environ["NETBOX_URL"] = "http://localhost:9999"  # unreachable
os.environ["ALERTMANAGER_WEBHOOK_SECRET"] = "test-secret"
os.environ["PROMETHEUS_FILE_SD_DIR"] = "/tmp/test_file_sd"
os.environ["RUNBOOK_SCRIPTS_DIR"] = os.path.join(os.path.dirname(__file__), "..", "runbooks")
os.environ["DEBUG"] = "true"

os.makedirs("/tmp/test_file_sd", exist_ok=True)
