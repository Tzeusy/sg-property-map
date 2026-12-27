"""Tests for geodata baseline ingestion jobs."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

import main.geodata.baseline_ingestion as baseline_module
from main.geodata.adapters import GEO_DATASET_KEYS
from main.geodata.baseline_ingestion import (
    _resolve_lta_datamall_api_key,
    _select_api_key_for_source,
    extract_unresolved_wikipedia_mall_names,
    ingest_dataset_baseline,
    run_baseline_ingestion,
)
from main.geodata.source_config import (
    GeoSourceDefinition,
    load_geodata_source_policies,
    load_source_payload,
)

_DATASET_COUNT = len(GEO_DATASET_KEYS)


class _FakeSession:
    def __init__(self) -> None:
        self.snapshots: list[Any] = []
        self._next_id = 1

    def add(self, obj: Any) -> None:
        obj.id = self._next_id
        self._next_id += 1
        self.snapshots.append(obj)

    async def flush(self) -> None:  # pragma: no cover - trivial async shim
        return None


def _install_latest_snapshot_patch(
    monkeypatch: pytest.MonkeyPatch,
    session: _FakeSession,
) -> None:
    async def _fake_latest_published_snapshot(
        _session: _FakeSession,
        *,
        dataset_key: str,
        source_name: str,
    ) -> Any:
        matches = [
            row
            for row in session.snapshots
            if row.dataset_key == dataset_key
            and row.source_name == source_name
            and row.status == "published"
        ]
        return matches[-1] if matches else None

    monkeypatch.setattr(
        baseline_module,
        "_get_latest_published_snapshot",
        _fake_latest_published_snapshot,
    )


async def test_run_baseline_ingestion_is_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    first = await run_baseline_ingestion(cast(Any, session), api_key="")

    assert len(first.results) == _DATASET_COUNT
    assert first.published == _DATASET_COUNT
    assert first.skipped == 0
    assert first.failed == 0

    snapshots = session.snapshots
    # Fixture-only mode selects committed offline sources without failed live attempts.
    assert len(snapshots) == _DATASET_COUNT
    published = [s for s in snapshots if s.status == "published"]
    assert len(published) == _DATASET_COUNT
    assert all(len(row.schema_fingerprint) == 64 for row in published)

    second = await run_baseline_ingestion(cast(Any, session), api_key="")

    assert len(second.results) == _DATASET_COUNT
    assert second.published == 0
    assert second.skipped == _DATASET_COUNT
    assert second.failed == 0

    snapshots_after = session.snapshots
    assert len(snapshots_after) == _DATASET_COUNT


async def test_run_baseline_ingestion_empty_key_uses_offline_shopping_mall_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicit empty key must not load the live Wikipedia mall primary."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    shopping_mall_policy = load_geodata_source_policies()["shopping_mall"]
    fixture_source = shopping_mall_policy.fallbacks[0]
    attempted_sources: list[GeoSourceDefinition] = []

    async def _load_offline_source(
        source: GeoSourceDefinition,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: dict[str, Any] | None = None,
    ) -> Any:
        del api_key, session, load_report
        attempted_sources.append(source)
        if source.extraction_method not in {"fixture_json", "shapefile"}:
            raise AssertionError(f"fixture-only ingestion attempted {source.source_name}")
        return load_source_payload(source)

    monkeypatch.setattr(
        baseline_module,
        "_load_source_payload_with_retry",
        _load_offline_source,
    )

    summary = await run_baseline_ingestion(
        cast(Any, session),
        dataset_keys=["shopping_mall"],
        api_key="",
    )

    assert summary.published == 1
    assert summary.results[0].source_name == fixture_source.source_name
    assert attempted_sources == [fixture_source]
    assert not [snapshot for snapshot in session.snapshots if snapshot.status == "failed"]


async def test_schema_fingerprint_is_compared_and_marked_on_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    bus_policy = policies["bus_stop"]
    # bus_stop primary is lta_datamall_api; use the fixture_json fallback directly
    fixture_source = bus_policy.fallbacks[0]
    fixture_policy = replace(bus_policy, primary=fixture_source, fallbacks=())

    first = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="bus_stop",
        policy=fixture_policy,
        api_key="",
    )
    assert first.status == "published"

    changed_payload = load_source_payload(fixture_source)
    assert isinstance(changed_payload, list)
    for row in changed_payload:
        row["zone"] = "CBD"

    changed_path = tmp_path / "bus_stops_changed.json"
    changed_path.write_text(json.dumps(changed_payload))

    changed_policy = replace(
        fixture_policy,
        primary=replace(fixture_source, path=changed_path),
    )

    second = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="bus_stop",
        policy=changed_policy,
        api_key="",
    )
    assert second.status == "published"

    published_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "bus_stop" and row.status == "published"
    ]

    assert len(published_rows) == 2
    assert published_rows[1].schema_changed is True
    assert (
        published_rows[1].previous_schema_fingerprint
        == published_rows[0].schema_fingerprint
    )


async def test_required_field_validation_blocks_publishing_malformed_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    train_policy = policies["train_station"]
    # Use the fixture fallback as a valid fixture_json source for this schema test.
    # The fallback has the pre-computed shapefile-format records with lat/lon.
    assert len(train_policy.fallbacks) > 0, (
        "train_station must have a fixture fallback for this test"
    )
    fixture_source = train_policy.fallbacks[0]
    fixture_policy = replace(train_policy, primary=fixture_source, fallbacks=())

    first = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="train_station",
        policy=fixture_policy,
        api_key="",
    )
    assert first.status == "published"

    broken_payload = load_source_payload(fixture_source)
    assert isinstance(broken_payload, list)
    for row in broken_payload:
        row.pop("lat", None)

    broken_path = tmp_path / "train_stations_broken.json"
    broken_path.write_text(json.dumps(broken_payload))

    broken_policy = replace(
        fixture_policy,
        primary=replace(fixture_source, path=broken_path),
        fallbacks=(),
    )

    failed = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="train_station",
        policy=broken_policy,
        api_key="",
    )

    assert failed.status == "failed"
    assert failed.message is not None
    assert "missing required fields" in failed.message

    rows = [row for row in session.snapshots if row.dataset_key == "train_station"]

    assert len(rows) == 2
    assert rows[0].status == "published"
    assert rows[1].status == "failed"
    assert rows[1].published_at is None


async def test_fallback_source_is_used_when_primary_load_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    bus_policy = policies["bus_stop"]
    # Use the fixture_json fallback as a known-good source for this test
    fixture_source = bus_policy.fallbacks[0]

    # Build a broken fixture_json primary pointing to a missing file
    broken_primary = replace(
        fixture_source,
        source_name="broken_primary",
        path=tmp_path / "missing_primary_payload.json",
    )
    fallback_policy = replace(bus_policy, primary=broken_primary, fallbacks=(fixture_source,))

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="bus_stop",
        policy=fallback_policy,
        api_key="",
    )

    assert result.status == "published"
    assert result.source_name == fixture_source.source_name
    assert result.message is not None
    assert "fallback source used" in result.message

    failed_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "bus_stop" and row.status == "failed"
    ]
    published_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "bus_stop" and row.status == "published"
    ]

    assert len(failed_rows) == 1
    assert failed_rows[0].source_name == broken_primary.source_name
    assert len(published_rows) == 1
    assert published_rows[0].source_name == fixture_source.source_name


async def test_all_sources_failing_returns_last_failed_result(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """When all configured sources fail, ingestion returns the last failure and persists
    a failed snapshot for each attempted source."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    bus_policy = policies["bus_stop"]
    # Use the fixture_json fallback as the base for constructing broken sources
    fixture_source = bus_policy.fallbacks[0]

    broken_primary = replace(
        fixture_source,
        source_name="broken_primary",
        path=tmp_path / "missing_primary_payload.json",
    )
    broken_fallback = replace(
        fixture_source,
        source_name="broken_fallback",
        path=tmp_path / "missing_fallback_payload.json",
    )
    all_broken_policy = replace(
        bus_policy,
        primary=broken_primary,
        fallbacks=(broken_fallback,),
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="bus_stop",
        policy=all_broken_policy,
        api_key="",
    )

    assert result.status == "failed"
    assert result.source_name == broken_fallback.source_name

    failed_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "bus_stop" and row.status == "failed"
    ]
    published_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "bus_stop" and row.status == "published"
    ]

    assert len(failed_rows) == 2
    assert {row.source_name for row in failed_rows} == {
        broken_primary.source_name,
        broken_fallback.source_name,
    }
    assert len(published_rows) == 0


async def test_train_station_shapefile_primary_loads_and_publishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_baseline_ingestion() loads train_station from shapefile primary and publishes.

    Verifies acceptance criterion #3: run_baseline_ingestion() successfully loads
    from the shapefile and publishes a snapshot with the expected record count.
    """
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    train_policy = policies["train_station"]

    assert train_policy.primary.extraction_method == "shapefile", (
        "train_station primary must be shapefile"
    )
    assert len(train_policy.fallbacks) > 0, (
        "train_station must have at least one fallback"
    )
    assert train_policy.fallbacks[0].extraction_method == "fixture_json", (
        "train_station first fallback must be fixture_json"
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="train_station",
        policy=train_policy,
        api_key="",
    )

    assert result.status == "published"
    assert result.source_name == train_policy.primary.source_name
    # 231 shapefile polygons → 204 unique stn_nam_de entries after dedup →
    # station code enrichment expands matched stations to per-code records (215
    # codes) while unmatched depots/facilities are kept as-is (~20 entries),
    # giving ~235 pre-adapter rows.  After adapter dedup_by_external_id the
    # final count stabilises around 232 unique stn_code / stn_nam_de values.
    assert result.record_count > 200, (
        f"Expected > 200 enriched train station records, got {result.record_count}"
    )

    published = [s for s in session.snapshots if s.status == "published"]
    assert len(published) == 1
    assert published[0].extraction_method == "shapefile"


async def test_train_station_fixture_fallback_triggers_when_shapefile_broken(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    """When the shapefile path is broken, the fixture_json fallback is used.

    Verifies acceptance criterion #4: fallback triggers correctly when shapefile
    path is broken.
    """
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    train_policy = policies["train_station"]
    fixture_fallback = train_policy.fallbacks[0]

    # Replace the shapefile primary with a broken path
    broken_primary = replace(
        train_policy.primary,
        path=tmp_path / "nonexistent_shapefile.shp",
    )
    broken_primary_policy = replace(
        train_policy,
        primary=broken_primary,
        fallbacks=(fixture_fallback,),
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="train_station",
        policy=broken_primary_policy,
        api_key="",
    )

    # Fallback should succeed and publish the fixture data
    assert result.status == "published"
    assert result.source_name == fixture_fallback.source_name
    assert result.message is not None
    assert "fallback source used" in result.message

    failed_rows = [s for s in session.snapshots if s.status == "failed"]
    published_rows = [s for s in session.snapshots if s.status == "published"]

    # One failed snapshot for the broken shapefile primary
    assert len(failed_rows) == 1
    assert failed_rows[0].source_name == broken_primary.source_name
    # One published snapshot from the fixture fallback
    assert len(published_rows) == 1
    assert published_rows[0].source_name == fixture_fallback.source_name
    assert published_rows[0].extraction_method == "fixture_json"


# ---------------------------------------------------------------------------
# Tests for _select_api_key_for_source: per-extraction-method key routing
# ---------------------------------------------------------------------------


def _make_source(extraction_method: str) -> GeoSourceDefinition:
    """Build a minimal GeoSourceDefinition with the given extraction_method."""
    return GeoSourceDefinition(
        source_name=f"test_{extraction_method}",
        adapter="bus_stop",
        extraction_method=extraction_method,
        path=None,
        dataset_id="SomeEndpoint",
    )


def test_select_api_key_for_source_data_gov_sg() -> None:
    """data_gov_sg_api sources receive data_gov_sg_api_key."""
    source = _make_source("data_gov_sg_api")
    key = _select_api_key_for_source(
        source,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )
    assert key == "dg-key"


def test_select_api_key_for_source_lta_datamall() -> None:
    """lta_datamall_api sources receive lta_datamall_api_key."""
    source = _make_source("lta_datamall_api")
    key = _select_api_key_for_source(
        source,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )
    assert key == "lta-key"


def test_select_api_key_for_source_fixture_json() -> None:
    """fixture_json sources receive an empty string (no API key needed)."""
    source = _make_source("fixture_json")
    key = _select_api_key_for_source(
        source,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )
    assert key == ""


def test_select_api_key_for_source_shapefile() -> None:
    """shapefile sources receive an empty string (no API key needed)."""
    source = _make_source("shapefile")
    key = _select_api_key_for_source(
        source,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )
    assert key == ""


# ---------------------------------------------------------------------------
# Tests for run_baseline_ingestion: auto-resolution routes correct keys
# ---------------------------------------------------------------------------


def test_resolve_lta_datamall_api_key_strips_settings_value() -> None:
    assert _resolve_lta_datamall_api_key("  lta-settings-key  ") == "lta-settings-key"
    assert _resolve_lta_datamall_api_key("") == ""


async def test_run_baseline_ingestion_routes_lta_key_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_baseline_ingestion routes LTA key directly from settings."""
    captured_calls: list[dict[str, Any]] = []

    async def _fake_ingest(
        session: Any,
        *,
        dataset_key: str,
        policy: Any,
        data_gov_sg_api_key: str = "",
        lta_datamall_api_key: str = "",
        onemap_themes_api_key: str = "",
        api_key: str = "",
        accept_smaller: bool = False,
    ) -> Any:
        captured_calls.append(
            {
                "dataset_key": dataset_key,
                "data_gov_sg_api_key": data_gov_sg_api_key,
                "lta_datamall_api_key": lta_datamall_api_key,
                "onemap_themes_api_key": onemap_themes_api_key,
            }
        )
        result = MagicMock()
        result.status = "published"
        return result

    monkeypatch.setattr(baseline_module, "ingest_dataset_baseline", _fake_ingest)

    fake_settings = MagicMock()
    fake_settings.data_gov_sg_api_key = "dg-resolved"
    fake_settings.lta_datamall_api_key = "  lta-resolved  "
    fake_settings.onemap_email = ""
    fake_settings.onemap_password = ""

    monkeypatch.setattr(
        baseline_module,
        "load_geodata_source_policies",
        lambda config_path=None: {
            key: MagicMock() for key in ("bus_stop", "bus_route", "bus_service", "hawker_centre")
        },
    )

    import main.config.settings as settings_mod

    monkeypatch.setattr(settings_mod, "get_settings", lambda: fake_settings)

    session = MagicMock()

    # Patch _resolve_dataset_keys to only return bus datasets for a focused test
    monkeypatch.setattr(
        baseline_module,
        "_resolve_dataset_keys",
        lambda keys: ("bus_stop", "bus_route", "bus_service"),
    )

    await run_baseline_ingestion(cast(Any, session), api_key=None)

    assert len(captured_calls) == 3
    for call in captured_calls:
        assert call["lta_datamall_api_key"] == "lta-resolved", (
            f"Expected lta_datamall_api_key='lta-resolved' for {call['dataset_key']}, "
            f"got '{call['lta_datamall_api_key']}'"
        )
        assert call["data_gov_sg_api_key"] == "dg-resolved"


async def test_run_baseline_ingestion_routes_data_gov_key_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """run_baseline_ingestion resolves data_gov_sg_api_key for data.gov.sg sources."""
    captured_calls: list[dict[str, Any]] = []

    async def _fake_ingest(
        session: Any,
        *,
        dataset_key: str,
        policy: Any,
        data_gov_sg_api_key: str = "",
        lta_datamall_api_key: str = "",
        onemap_themes_api_key: str = "",
        api_key: str = "",
        accept_smaller: bool = False,
    ) -> Any:
        captured_calls.append(
            {
                "dataset_key": dataset_key,
                "data_gov_sg_api_key": data_gov_sg_api_key,
                "lta_datamall_api_key": lta_datamall_api_key,
                "onemap_themes_api_key": onemap_themes_api_key,
            }
        )
        result = MagicMock()
        result.status = "published"
        return result

    monkeypatch.setattr(baseline_module, "ingest_dataset_baseline", _fake_ingest)

    fake_settings = MagicMock()
    fake_settings.data_gov_sg_api_key = "dg-resolved"
    fake_settings.lta_datamall_api_key = "lta-resolved"
    fake_settings.onemap_email = ""
    fake_settings.onemap_password = ""

    import main.config.settings as settings_mod

    monkeypatch.setattr(settings_mod, "get_settings", lambda: fake_settings)

    monkeypatch.setattr(
        baseline_module,
        "_resolve_dataset_keys",
        lambda keys: ("hawker_centre",),
    )
    monkeypatch.setattr(
        baseline_module,
        "load_geodata_source_policies",
        lambda config_path=None: {"hawker_centre": MagicMock()},
    )

    session = MagicMock()
    await run_baseline_ingestion(cast(Any, session), api_key=None)

    assert len(captured_calls) == 1
    assert captured_calls[0]["data_gov_sg_api_key"] == "dg-resolved"
    assert captured_calls[0]["lta_datamall_api_key"] == "lta-resolved"


async def test_run_baseline_ingestion_explicit_api_key_used_for_all_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When api_key is provided explicitly, it is passed uniformly for all sources."""
    captured_calls: list[dict[str, Any]] = []

    async def _fake_ingest(
        session: Any,
        *,
        dataset_key: str,
        policy: Any,
        data_gov_sg_api_key: str = "",
        lta_datamall_api_key: str = "",
        onemap_themes_api_key: str = "",
        api_key: str = "",
        accept_smaller: bool = False,
    ) -> Any:
        captured_calls.append(
            {
                "dataset_key": dataset_key,
                "data_gov_sg_api_key": data_gov_sg_api_key,
                "lta_datamall_api_key": lta_datamall_api_key,
                "onemap_themes_api_key": onemap_themes_api_key,
            }
        )
        result = MagicMock()
        result.status = "published"
        return result

    monkeypatch.setattr(baseline_module, "ingest_dataset_baseline", _fake_ingest)
    monkeypatch.setattr(
        baseline_module,
        "_resolve_dataset_keys",
        lambda keys: ("bus_stop", "hawker_centre"),
    )
    monkeypatch.setattr(
        baseline_module,
        "load_geodata_source_policies",
        lambda config_path=None: {
            "bus_stop": MagicMock(),
            "hawker_centre": MagicMock(),
        },
    )

    session = MagicMock()
    await run_baseline_ingestion(cast(Any, session), api_key="explicit-key")

    assert len(captured_calls) == 2
    for call in captured_calls:
        assert call["data_gov_sg_api_key"] == "explicit-key"
        assert call["lta_datamall_api_key"] == "explicit-key"
        assert call["onemap_themes_api_key"] == "explicit-key"


async def test_ingest_dataset_baseline_uses_lta_key_for_lta_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ingest_dataset_baseline passes lta_datamall_api_key to LTA primary sources."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    bus_policy = policies["bus_stop"]
    # bus_stop primary is lta_datamall_api; we need to verify it receives lta key
    lta_primary = bus_policy.primary
    assert lta_primary.extraction_method == "lta_datamall_api"

    # Track what api_key is passed to _load_source_payload_with_retry
    captured_api_keys: list[str] = []

    async def _fake_load_with_retry(
        source: GeoSourceDefinition,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: dict[str, Any] | None = None,
    ) -> Any:
        captured_api_keys.append(api_key)
        # Simulate successful LTA API response using fixture data
        fixture_source = bus_policy.fallbacks[0]
        from main.geodata.source_config import load_source_payload

        return load_source_payload(fixture_source)

    monkeypatch.setattr(
        baseline_module, "_load_source_payload_with_retry", _fake_load_with_retry
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="bus_stop",
        policy=bus_policy,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )

    assert result.status == "published"
    assert len(captured_api_keys) == 1
    assert captured_api_keys[0] == "lta-key", (
        f"Expected 'lta-key' to be passed to LTA primary, got '{captured_api_keys[0]}'"
    )


async def test_ingest_dataset_baseline_uses_data_gov_key_for_data_gov_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ingest_dataset_baseline passes data_gov_sg_api_key to data.gov.sg primary sources."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    hawker_policy = policies["hawker_centre"]
    # hawker_centre primary is data_gov_sg_api
    dg_primary = hawker_policy.primary
    assert dg_primary.extraction_method == "data_gov_sg_api"

    captured_api_keys: list[str] = []

    async def _fake_load_with_retry(
        source: GeoSourceDefinition,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: dict[str, Any] | None = None,
    ) -> Any:
        captured_api_keys.append(api_key)
        # Return fixture fallback data to simulate a successful parse
        fixture_source = hawker_policy.fallbacks[0]
        from main.geodata.source_config import load_source_payload

        return load_source_payload(fixture_source)

    monkeypatch.setattr(
        baseline_module, "_load_source_payload_with_retry", _fake_load_with_retry
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="hawker_centre",
        policy=hawker_policy,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )

    assert result.status == "published"
    assert len(captured_api_keys) == 1
    assert captured_api_keys[0] == "dg-key", (
        f"Expected 'dg-key' to be passed to data.gov.sg primary, got '{captured_api_keys[0]}'"
    )


async def test_ingest_dataset_baseline_uses_empty_key_for_wikipedia_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shopping mall wikipedia primary should not receive API-key injection."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    shopping_mall_policy = policies["shopping_mall"]
    wikipedia_primary = shopping_mall_policy.primary
    assert wikipedia_primary.extraction_method == "wikipedia_shopping_malls"
    assert len(shopping_mall_policy.fallbacks) > 0

    captured_api_keys: list[str] = []

    async def _fake_load_with_retry(
        source: GeoSourceDefinition,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: dict[str, Any] | None = None,
    ) -> Any:
        captured_api_keys.append(api_key)
        fixture_source = shopping_mall_policy.fallbacks[0]
        return load_source_payload(fixture_source)

    monkeypatch.setattr(
        baseline_module, "_load_source_payload_with_retry", _fake_load_with_retry
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="shopping_mall",
        policy=shopping_mall_policy,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
        onemap_themes_api_key="onemap-key",
    )

    assert result.status == "published"
    assert result.source_name == wikipedia_primary.source_name
    assert len(captured_api_keys) == 1
    assert captured_api_keys[0] == ""


async def test_ingest_dataset_baseline_uses_data_gov_key_for_hawker_centre_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """hawker_centre primary is data.gov.sg and receives data_gov_sg_api_key."""
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    hawker_centre_policy = policies["hawker_centre"]
    dg_primary = hawker_centre_policy.primary
    assert dg_primary.extraction_method == "data_gov_sg_api"
    assert len(hawker_centre_policy.fallbacks) > 0

    captured_api_keys: list[str] = []

    async def _fake_load_with_retry(
        source: GeoSourceDefinition,
        *,
        api_key: str = "",
        session: Any | None = None,
        load_report: dict[str, Any] | None = None,
    ) -> Any:
        captured_api_keys.append(api_key)
        fixture_source = hawker_centre_policy.fallbacks[0]

        return load_source_payload(fixture_source)

    monkeypatch.setattr(
        baseline_module, "_load_source_payload_with_retry", _fake_load_with_retry
    )

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="hawker_centre",
        policy=hawker_centre_policy,
        data_gov_sg_api_key="dg-key",
        lta_datamall_api_key="lta-key",
    )

    assert result.status == "published"
    assert result.source_name == dg_primary.source_name
    assert len(captured_api_keys) == 1
    assert captured_api_keys[0] == "dg-key"


async def test_hawker_centre_primary_falls_back_to_fixture_without_data_gov_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _FakeSession()
    _install_latest_snapshot_patch(monkeypatch, session)

    policies = load_geodata_source_policies()
    hawker_centre_policy = policies["hawker_centre"]
    assert hawker_centre_policy.primary.extraction_method == "data_gov_sg_api"
    assert len(hawker_centre_policy.fallbacks) == 1
    fallback = hawker_centre_policy.fallbacks[0]
    assert fallback.extraction_method == "fixture_json"

    result = await ingest_dataset_baseline(
        cast(Any, session),
        dataset_key="hawker_centre",
        policy=hawker_centre_policy,
        data_gov_sg_api_key="",
        lta_datamall_api_key="",
    )

    assert result.status == "published"
    assert result.source_name == fallback.source_name
    assert result.message is not None
    assert "fallback source used" in result.message

    failed_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "hawker_centre" and row.status == "failed"
    ]
    published_rows = [
        row
        for row in session.snapshots
        if row.dataset_key == "hawker_centre" and row.status == "published"
    ]

    assert len(failed_rows) == 1
    assert failed_rows[0].source_name == hawker_centre_policy.primary.source_name
    assert len(published_rows) == 1
    assert published_rows[0].source_name == fallback.source_name


def test_extract_unresolved_wikipedia_mall_names_from_summary() -> None:
    unresolved = extract_unresolved_wikipedia_mall_names(
        baseline_module.BaselineRunSummary(
            results=(
                baseline_module.BaselineIngestionResult(
                    dataset_key="shopping_mall",
                    status="published",
                    source_name="wikipedia_shopping_malls",
                    snapshot_id=1,
                    record_count=2,
                    schema_fingerprint="a",
                    payload_fingerprint="b",
                    load_report={
                        "wikipedia_shopping_malls": {
                            "unresolved_names": ["Ghost Mall", "Orphan Plaza"],
                        }
                    },
                ),
                baseline_module.BaselineIngestionResult(
                    dataset_key="hawker_centre",
                    status="published",
                    source_name="data_gov",
                    snapshot_id=2,
                    record_count=1,
                    schema_fingerprint="c",
                    payload_fingerprint="d",
                ),
            )
        )
    )

    assert unresolved == ("Ghost Mall", "Orphan Plaza")


# --- Wave 1 regression tests (S5-02 retry, backoff bounds, 408, transport backoff, cooldown) ---


async def test_load_source_payload_with_retry_retries_408_and_transport_with_bounded_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    baseline_module._HOST_COOLDOWN.reset()
    try:
        source = GeoSourceDefinition(
            source_name="test_api_source",
            adapter="bus_stop",
            extraction_method="lta_datamall_api",
        )

        # 1. HTTP 408 and transport errors both back off within [1.0, 60.0] and succeed on retry.
        req = httpx.Request("GET", "https://api.example.invalid/v1/stops")
        attempts = 0
        delays: list[float] = []

        async def _fake_sleep(seconds: float) -> None:
            delays.append(seconds)

        async def _flaky_load(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise httpx.HTTPStatusError(
                    "timeout",
                    request=req,
                    response=httpx.Response(408, request=req),
                )
            if attempts == 2:
                raise TimeoutError("socket timed out")
            if attempts == 3:
                raise ConnectionError("connection reset")
            return [{"ok": True}]

        monkeypatch.setattr(baseline_module.asyncio, "sleep", _fake_sleep)
        monkeypatch.setattr(baseline_module, "load_source_payload_async", _flaky_load)

        payload = await baseline_module._load_source_payload_with_retry(source)
        assert payload == [{"ok": True}]
        assert attempts == 4
        assert len(delays) == 3
        assert all(1.0 <= d <= 60.0 for d in delays)
    finally:
        baseline_module._HOST_COOLDOWN.reset()


async def test_load_source_payload_with_retry_never_exceeds_60s_cap_even_with_jitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta
    from email.utils import format_datetime

    baseline_module._HOST_COOLDOWN.reset()
    try:
        # Force high random jitter and large attempt index to verify strict 60s cap.
        monkeypatch.setattr(baseline_module.random, "uniform", lambda _a, b: b)
        for attempt in range(1, 12):
            delay = baseline_module._bounded_backoff_seconds(attempt)
            assert 1.0 <= delay <= 60.0
        assert baseline_module._bounded_backoff_seconds(1, retry_after="999") == 60.0
        assert baseline_module._bounded_backoff_seconds(1, retry_after="0.1") == 1.0
        future_date = format_datetime(datetime.now(UTC) + timedelta(seconds=300), usegmt=True)
        past_date = format_datetime(datetime.now(UTC) - timedelta(seconds=30), usegmt=True)
        assert baseline_module._bounded_backoff_seconds(1, retry_after=future_date) == 60.0
        assert baseline_module._bounded_backoff_seconds(1, retry_after=past_date) == 1.0
    finally:
        baseline_module._HOST_COOLDOWN.reset()


async def test_load_source_payload_with_retry_triggers_host_cooldown_on_repeated_429_or_403(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    baseline_module._HOST_COOLDOWN.reset()
    try:
        source = GeoSourceDefinition(
            source_name="rate_limited_api",
            adapter="bus_stop",
            extraction_method="lta_datamall_api",
        )
        req = httpx.Request("GET", "https://ratelimit.example.invalid/v1/data")
        calls = 0
        delays: list[float] = []

        async def _fake_sleep(seconds: float) -> None:
            delays.append(seconds)

        async def _always_429(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            raise httpx.HTTPStatusError(
                "too many requests",
                request=req,
                response=httpx.Response(429, request=req),
            )

        monkeypatch.setattr(baseline_module.asyncio, "sleep", _fake_sleep)
        monkeypatch.setattr(baseline_module, "load_source_payload_async", _always_429)

        # Second consecutive 429 triggers host cooldown and stops retrying immediately.
        with pytest.raises(httpx.HTTPStatusError):
            await baseline_module._load_source_payload_with_retry(source)
        assert calls == 2
        assert len(delays) == 1
        assert 1.0 <= delays[0] <= 60.0

        # Immediate follow-up request to the same host is short-circuited by HostCooldownError.
        with pytest.raises(baseline_module.HostCooldownError):
            await baseline_module._load_source_payload_with_retry(source)
        assert calls == 2

        # Repeated 403 across two calls also triggers cooldown without retrying non-transient 403.
        baseline_module._HOST_COOLDOWN.reset()
        calls_403 = 0

        async def _always_403(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal calls_403
            calls_403 += 1
            raise httpx.HTTPStatusError(
                "forbidden",
                request=req,
                response=httpx.Response(403, request=req),
            )

        monkeypatch.setattr(baseline_module, "load_source_payload_async", _always_403)
        with pytest.raises(httpx.HTTPStatusError):
            await baseline_module._load_source_payload_with_retry(source)
        assert calls_403 == 1
        with pytest.raises(httpx.HTTPStatusError):
            await baseline_module._load_source_payload_with_retry(source)
        assert calls_403 == 2
        with pytest.raises(baseline_module.HostCooldownError):
            await baseline_module._load_source_payload_with_retry(source)
        assert calls_403 == 2
    finally:
        baseline_module._HOST_COOLDOWN.reset()
