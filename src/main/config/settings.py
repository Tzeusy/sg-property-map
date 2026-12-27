"""Application settings loaded from .env (secrets) and YAML (domain config)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root — three levels up from src/main/config/settings.py
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_CONFIG_DIR = _PROJECT_ROOT / "config"

# Environment-specific secrets file: ~/secrets/.{ENVIRONMENT}.env
# Read ENVIRONMENT early so the correct secrets file is included in env_file.
_ENV = os.environ.get("ENVIRONMENT", "dev")
_SECRETS_ENV_FILE = Path.home() / "secrets" / f".{_ENV}.env"


def _load_yaml(filename: str) -> dict[str, Any]:
    """Load a YAML file from the config/ directory, returning {} if missing or empty."""
    path = _CONFIG_DIR / filename
    if not path.exists():
        return {}
    text = path.read_text()
    return yaml.safe_load(text) or {}


class Settings(BaseSettings):
    """Runtime settings sourced from environment variables / .env file."""

    # Env file precedence (last wins): ~/secrets/.{ENV}.env → .env
    # Missing files are silently skipped by pydantic-settings.
    model_config = SettingsConfigDict(
        env_file=(_SECRETS_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Government / geodata API credentials (from .env / environment) ---
    data_gov_sg_api_key: str = ""
    lta_datamall_api_key: str = ""
    onemap_email: str = ""
    onemap_password: str = ""
    ura_api_access_key: str = ""

    # --- Database ---
    database_url: str = Field(
        default="postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent",
        description="PostgreSQL connection URL",
    )

    # --- Application ---
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)",
    )
    environment: str = Field(
        default="development",
        description="Runtime environment: development, staging, or production",
    )

    # --- Telemetry (OpenTelemetry) ---
    enable_telemetry: bool = Field(
        default=False,
        description="Enable OpenTelemetry tracing, metrics, and log export",
    )
    otel_service_name: str = Field(
        default="property-agent",
        description="OpenTelemetry service name",
    )
    otel_service_version: str = Field(
        default="0.1.0",
        description="OpenTelemetry service version",
    )
    otel_exporter_otlp_endpoint: str = Field(
        default="http://localhost:4318",
        description="OTLP exporter endpoint (HTTP/protobuf by default)",
    )

    # --- Geodata freshness thresholds ---
    geodata_transport_stale_after_hours: int = Field(
        default=1080,
        description=(
            "Mark transport geodata stale when last successful "
            "fetch exceeds this age (default 45 days)"
        ),
    )
    geodata_food_retail_stale_after_hours: int = Field(
        default=1080,
        description=(
            "Mark food-retail geodata stale when last successful "
            "fetch exceeds this age (default 45 days)"
        ),
    )

    # --- URA sync ---
    ura_sync_timeout_seconds: int = Field(
        default=1800,
        description=(
            "Maximum seconds to allow a URA transaction sync to run "
            "before raising asyncio.TimeoutError (default 30 minutes). "
            "Rental syncs fetch ~21 quarters (452k+ records) and the "
            "initial dedup/persist pass is DB-heavy. "
            "Set via URA_SYNC_TIMEOUT_SECONDS env var."
        ),
    )

    # --- Paths ---
    project_root: Path = _PROJECT_ROOT
    config_dir: Path = _CONFIG_DIR

    # --- Domain config (loaded from YAML at construction time) ---
    shortlist_config: dict[str, Any] = Field(default_factory=dict)
    scoring_config: dict[str, Any] = Field(default_factory=dict)
    sources_config: dict[str, Any] = Field(default_factory=dict)
    amenity_sources_config: dict[str, Any] = Field(default_factory=dict)
    transport_styles_config: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        """Return True when running in the production environment."""
        return self.environment == "production"

    def model_post_init(self, __context: Any) -> None:
        """Load YAML domain configs after env vars are resolved."""
        if not self.shortlist_config:
            self.shortlist_config = _load_yaml("shortlist.yaml")
        if not self.scoring_config:
            self.scoring_config = _load_yaml("scoring.yaml")
        if not self.sources_config:
            self.sources_config = _load_yaml("sources.yaml")
        if not self.amenity_sources_config:
            self.amenity_sources_config = _load_yaml("amenity_sources.yaml")
        if not self.transport_styles_config:
            self.transport_styles_config = _load_yaml("transport_styles.yaml")


# Module-level singleton (lazy).
_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the shared Settings singleton, creating it on first call."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
