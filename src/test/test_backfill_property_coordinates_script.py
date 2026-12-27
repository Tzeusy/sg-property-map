from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from main.models.property import Property


def _load_script_module():
    script_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "backfill_property_coordinates.py"
    )
    spec = importlib.util.spec_from_file_location(
        "backfill_property_coordinates", script_path
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_parse_args_defaults() -> None:
    module = _load_script_module()

    args = module._parse_args([])

    assert args.batch_size == 100
    assert args.max_batches is None
    assert args.commit_per_batch is True
    assert args.skip_geocoding is False


@pytest.mark.asyncio
async def test_run_invokes_backfill_with_cli_args(
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load_script_module()

    args = SimpleNamespace(
        batch_size=25,
        max_batches=4,
        commit_per_batch=False,
        skip_geocoding=True,
    )

    mock_bind = object()
    mock_factory = MagicMock()
    mock_factory.kw = {"bind": mock_bind}

    mock_session = AsyncMock()

    class _SessionContext:
        async def __aenter__(self):
            return mock_session

        async def __aexit__(self, exc_type, exc, tb):
            return False

    mock_factory.return_value = _SessionContext()

    mock_geocoding = AsyncMock()
    stats = SimpleNamespace(
        properties_scanned=25,
        properties_updated=12,
        properties_overridden=2,
        properties_skipped=13,
        properties_promoted_from_listings=9,
        properties_geocoded=0,
        geocode_failures=0,
        batches_processed=4,
    )

    module._get_session_factory = MagicMock(return_value=mock_factory)
    module.init_db = AsyncMock()
    module.create_geocoding_service = MagicMock(return_value=mock_geocoding)
    module.backfill_property_coordinates = AsyncMock(return_value=stats)

    exit_code = await module._run(args)

    assert exit_code == 0
    module.init_db.assert_awaited_once_with(mock_bind)
    module.backfill_property_coordinates.assert_awaited_once_with(
        mock_session,
        geocoding=mock_geocoding,
        batch_size=25,
        max_batches=4,
        commit_per_batch=False,
        skip_geocoding=True,
    )
    mock_geocoding.close.assert_awaited_once()

    output = capsys.readouterr().out
    assert "properties_updated=12" in output
    assert "properties_overridden=2" in output
    assert "properties_promoted_from_listings=9" in output
    assert "properties_geocoded=0" in output


@pytest.mark.asyncio
async def test_repeated_provider_failures_enter_cooldown_and_skip_by_default(db_session) -> None:
    module = _load_script_module()

    property_row = Property(
        canonical_name="Bedroom in Chinatown",
        normalized_name_key="bedroom in chinatown",
        resolution_status="inferred",
        primary_source="99_co",
        geocode_status="pending",
    )
    db_session.add(property_row)
    await db_session.flush()

    geocoding = AsyncMock()
    geocoding.resolve_with_diagnostics = AsyncMock(
        return_value=SimpleNamespace(
            result=None,
            onemap_attempted=True,
            onemap_succeeded=False,
            nominatim_attempted=True,
            nominatim_succeeded=False,
        )
    )

    for _ in range(3):
        await module.backfill_property_coordinates(
            db_session,
            geocoding=geocoding,
            batch_size=10,
            commit_per_batch=False,
        )

    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert refreshed.geocode_onemap_failures == 3
    assert refreshed.geocode_nominatim_failures == 3
    assert refreshed.geocode_status == "cooldown"
    assert refreshed.geocode_next_attempt_at is not None
    assert refreshed.geocode_next_attempt_at > datetime.now(UTC).replace(tzinfo=None)

    geocoding.resolve_with_diagnostics.reset_mock()
    stats = await module.backfill_property_coordinates(
        db_session,
        geocoding=geocoding,
        batch_size=10,
        commit_per_batch=False,
    )

    assert stats.properties_scanned == 0
    geocoding.resolve_with_diagnostics.assert_not_awaited()


@pytest.mark.asyncio
async def test_success_resets_failure_counters_and_marks_property_resolved(db_session) -> None:
    module = _load_script_module()

    property_row = Property(
        canonical_name="Liang Seah Court",
        normalized_name_key="liang seah court",
        resolution_status="inferred",
        primary_source="99_co",
        geocode_status="cooldown",
        geocode_onemap_failures=3,
        geocode_nominatim_failures=3,
        geocode_next_attempt_at=(
            datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5)
        ),
    )
    db_session.add(property_row)
    await db_session.flush()

    geocoding = AsyncMock()
    geocoding.resolve_with_diagnostics = AsyncMock(
        return_value=SimpleNamespace(
            result=SimpleNamespace(lat=1.301, lon=103.856),
            onemap_attempted=True,
            onemap_succeeded=True,
            nominatim_attempted=False,
            nominatim_succeeded=False,
        )
    )

    stats = await module.backfill_property_coordinates(
        db_session,
        geocoding=geocoding,
        batch_size=10,
        commit_per_batch=False,
    )

    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert refreshed.lat == pytest.approx(1.301)
    assert refreshed.lon == pytest.approx(103.856)
    assert refreshed.geocode_status == "resolved"
    assert refreshed.geocode_onemap_failures == 0
    assert refreshed.geocode_nominatim_failures == 0
    assert refreshed.geocode_next_attempt_at is None
    assert refreshed.geocode_last_attempted_at is not None
    assert stats.properties_geocoded == 1


@pytest.mark.asyncio
async def test_pending_properties_are_prioritized_ahead_of_cooldown_rows(db_session) -> None:
    module = _load_script_module()

    cooldown_property = Property(
        canonical_name="Cooldown Property",
        normalized_name_key="cooldown property",
        resolution_status="inferred",
        primary_source="99_co",
        geocode_status="cooldown",
        geocode_next_attempt_at=(
            datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
        ),
    )
    pending_property = Property(
        canonical_name="Pending Property",
        normalized_name_key="pending property",
        resolution_status="inferred",
        primary_source="99_co",
        geocode_status="pending",
    )
    db_session.add_all([cooldown_property, pending_property])
    await db_session.flush()

    geocoding = AsyncMock()
    geocoding.resolve_with_diagnostics = AsyncMock(
        return_value=SimpleNamespace(
            result=None,
            onemap_attempted=True,
            onemap_succeeded=False,
            nominatim_attempted=True,
            nominatim_succeeded=False,
        )
    )

    await module.backfill_property_coordinates(
        db_session,
        geocoding=geocoding,
        batch_size=1,
        commit_per_batch=False,
    )

    refreshed_pending = await db_session.get(Property, pending_property.id)
    refreshed_cooldown = await db_session.get(Property, cooldown_property.id)
    assert refreshed_pending is not None
    assert refreshed_cooldown is not None
    assert refreshed_pending.geocode_onemap_failures == 1
    assert refreshed_cooldown.geocode_onemap_failures == 0


@pytest.mark.asyncio
async def test_geocoding_runs_outside_active_transaction(db_session) -> None:
    module = _load_script_module()

    property_row = Property(
        canonical_name="Transaction Boundary Towers",
        normalized_name_key="transaction boundary towers",
        resolution_status="inferred",
        primary_source="99_co",
        geocode_status="pending",
    )
    db_session.add(property_row)
    await db_session.flush()

    class _GeocodingStub:
        def __init__(self) -> None:
            self.calls = 0

        async def resolve_with_diagnostics(self, session, project, address):
            self.calls += 1
            assert session.in_transaction() is False
            return SimpleNamespace(
                result=None,
                onemap_attempted=True,
                onemap_succeeded=False,
                nominatim_attempted=False,
                nominatim_succeeded=False,
            )

    geocoding = _GeocodingStub()

    await module.backfill_property_coordinates(
        db_session,
        geocoding=geocoding,
        batch_size=10,
        commit_per_batch=False,
    )

    assert geocoding.calls == 1


@pytest.mark.asyncio
async def test_backfill_applies_property_coordinate_overrides_before_queue_scan(
    db_session,
) -> None:
    module = _load_script_module()

    property_row = Property(
        canonical_name="The Sail @ Marina Bay",
        normalized_name_key="the sail marina bay",
        lat=1.2800,
        lon=103.8500,
        resolution_status="inferred",
        primary_source="ura",
        geocode_status="resolved",
        coordinate_source="listing",
    )
    db_session.add(property_row)
    await db_session.flush()

    geocoding = AsyncMock()
    geocoding.resolve_with_diagnostics = AsyncMock()

    stats = await module.backfill_property_coordinates(
        db_session,
        geocoding=geocoding,
        batch_size=10,
        commit_per_batch=False,
    )

    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert refreshed.lat == pytest.approx(1.281019)
    assert refreshed.lon == pytest.approx(103.852639)
    assert refreshed.coordinate_source == "override"
    assert stats.properties_overridden == 1
    assert stats.properties_updated == 1
    assert stats.properties_scanned == 0
    geocoding.resolve_with_diagnostics.assert_not_awaited()
