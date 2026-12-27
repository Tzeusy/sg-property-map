"""Tests for the configuration/settings module."""

from __future__ import annotations

from pathlib import Path

from main.config.settings import Settings, _load_yaml


def test_load_yaml_missing_file(tmp_path: Path) -> None:
    """_load_yaml returns {} for a non-existent file."""
    del tmp_path
    result = _load_yaml("nonexistent.yaml")
    assert result == {}


def test_settings_defaults() -> None:
    """Settings can be instantiated with defaults."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.data_gov_sg_api_key == ""
    assert s.lta_datamall_api_key == ""
    assert s.onemap_email == ""
    assert s.onemap_password == ""
    assert s.ura_api_access_key == ""
    assert s.database_url == (
        "postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent"
    )
    assert s.log_level == "INFO"
    assert s.environment == "development"
    assert s.enable_telemetry is False
    assert s.ura_sync_timeout_seconds == 1800
    assert s.geodata_transport_stale_after_hours == 1080
    assert s.geodata_food_retail_stale_after_hours == 1080
    assert isinstance(s.shortlist_config, dict)
    assert isinstance(s.scoring_config, dict)
    assert isinstance(s.sources_config, dict)
    assert isinstance(s.amenity_sources_config, dict)
    assert isinstance(s.transport_styles_config, dict)
    assert set(s.sources_config) == {"ura", "hdb_rental", "hdb_resale"}


def test_settings_env_override() -> None:
    """Settings can be overridden via constructor kwargs (simulating env vars)."""
    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        ura_api_access_key="ura-test-key",
        lta_datamall_api_key="lta-test-key",
        data_gov_sg_api_key="dg-test-key",
        database_url="postgresql+asyncpg://user:pass@localhost:5432/test_db",
        ura_sync_timeout_seconds=900,
    )
    assert s.ura_api_access_key == "ura-test-key"
    assert s.lta_datamall_api_key == "lta-test-key"
    assert s.data_gov_sg_api_key == "dg-test-key"
    assert s.database_url == "postgresql+asyncpg://user:pass@localhost:5432/test_db"
    assert s.ura_sync_timeout_seconds == 900


def test_settings_project_root_is_valid() -> None:
    """Settings.project_root points to a directory with pyproject.toml."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.project_root.is_dir()
    assert (s.project_root / "pyproject.toml").is_file()


def test_settings_config_dir_is_valid() -> None:
    """Settings.config_dir points to the config/ directory."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.config_dir.is_dir()
    assert s.config_dir.name == "config"


def test_settings_fixture(settings: Settings) -> None:
    """The conftest settings fixture provides a working instance."""
    assert "postgresql+asyncpg://" in settings.database_url
    assert isinstance(settings.shortlist_config, dict)


def test_log_level_default() -> None:
    """Default log_level is INFO."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.log_level == "INFO"


def test_environment_default() -> None:
    """Default environment is development."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.environment == "development"


def test_is_production_false_by_default() -> None:
    """is_production is False in development."""
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.is_production is False


def test_is_production_true() -> None:
    """is_production is True when environment is production."""
    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="production",
    )
    assert s.is_production is True


def test_is_production_staging() -> None:
    """is_production is False when environment is staging."""
    s = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="staging",
    )
    assert s.is_production is False
