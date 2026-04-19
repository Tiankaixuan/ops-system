"""
Configuration — reads from environment variables.
"""

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://monitor:monitor_pass@localhost:5432/monitor_db"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # NetBox
    NETBOX_URL: str = "http://localhost:8000"
    NETBOX_TOKEN: str = ""

    # Prometheus file_sd output directory
    PROMETHEUS_FILE_SD_DIR: str = "./configs/prometheus/file_sd"

    # Webhook security
    ALERTMANAGER_WEBHOOK_SECRET: str = "webhook-secret-change-me"
    NETBOX_WEBHOOK_SECRET: str = ""

    # Runbook scripts directory
    RUNBOOK_SCRIPTS_DIR: str = "./runbooks"

    # App
    APP_TITLE: str = "Unified Monitoring & Alerting Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Sync intervals (seconds)
    NETBOX_SYNC_INTERVAL: int = 300
    FILE_SD_REFRESH_INTERVAL: int = 60

    class Config:
        env_file = ".env"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
