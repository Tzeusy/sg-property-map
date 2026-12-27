from __future__ import annotations

import argparse
import gzip
import json
import math
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar, Literal
from unittest.mock import patch

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from main.application.queries.geodata import (
    ResidentialBuildingsQuery,
    query_residential_buildings,
)
from main.application.queries.observability import PARITY_VERIFICATION_QUERY_CONTEXT
from main.application.queries.transactions import (
    TransactionHeatmapQuery,
    query_transaction_heatmap,
)
from main.config.settings import get_settings
from main.db import session as session_module
from main.heatmap.filter_semantics import (
    matches_contract_date_range,
    matches_room_count,
    matches_sqft_range,
    validate_heatmap_filter_ranges,
)
from main.models.property import Property
from main.models.transaction import Transaction
from main.public_export import verify as export_verify_module
from main.public_export.service import (
    build_static_public_datasets,
    export_static_public_artifacts,
)
from main.public_export.verify import (
    VerificationReport,
    _collect_mismatch_paths,
    _run,
    verify_static_public_gates,
)


@pytest.fixture(autouse=True)
def _patch_session_factory(db_engine: AsyncEngine):
    """Ensure _get_session_factory returns a factory bound to the test engine.

    Also reset the module-level cached engine/factory so stale connections
    from a previous test's event loop are not reused.
    """
    factory = async_sessionmaker(bind=db_engine, class_=AsyncSession, expire_on_commit=False)
    old_engine = session_module._engine
    old_factory = session_module._session_factory
    session_module._engine = None
    session_module._session_factory = None
    with (
        patch.object(session_module, "_get_session_factory", return_value=factory),
        patch.object(export_verify_module, "_get_session_factory", return_value=factory),
    ):
        yield
    session_module._engine = old_engine
    session_module._session_factory = old_factory


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _dataset_path_from_manifest(output_dir: Path, dataset_key: str) -> Path:
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    dataset_entry = manifest["datasets"][dataset_key]
    dataset_relative_path = dataset_entry["path"]
    return output_dir / dataset_relative_path


def _manifest(output_dir: Path) -> dict[str, Any]:
    return json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))


def _dataset_payload_from_manifest(
    output_dir: Path,
    *,
    dataset_key: str,
) -> dict[str, Any]:
    manifest = _manifest(output_dir)
    dataset_entry = manifest["datasets"][dataset_key]
    relative_path = dataset_entry["path"]
    content_encoding = dataset_entry.get("content_encoding")
    payload_bytes = (output_dir / relative_path).read_bytes()
    if content_encoding == "gzip" or relative_path.endswith(".gz"):
        payload_bytes = gzip.decompress(payload_bytes)
    return json.loads(payload_bytes.decode("utf-8"))


def _normalize_zoom(zoom: int | None) -> int:
    if zoom is None:
        return 15
    return max(5, min(20, round(zoom)))


def _normalize_max_points(max_points: int | None) -> int:
    if max_points is None:
        return 2000
    points = round(max_points)
    if points < 1:
        return 2000
    return min(points, 5000)


def _heatmap_grid_size_deg(zoom: int) -> float:
    if zoom <= 9:
        return 0.02
    if zoom <= 11:
        return 0.01
    if zoom <= 13:
        return 0.005
    if zoom <= 15:
        return 0.0025
    return 0.001


def _resolve_viewport_bounds(
    params: dict[str, Any],
    grid_size_deg: float,
) -> tuple[float, float, float, float] | None:
    def _coerce_float(value: Any, *, field: str) -> float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            msg = f"{field} must be numeric"
            raise ValueError(msg)
        return float(value)

    min_lat = params.get("min_lat")
    max_lat = params.get("max_lat")
    min_lon = params.get("min_lon")
    max_lon = params.get("max_lon")
    bounds = [min_lat, max_lat, min_lon, max_lon]
    if all(value is None for value in bounds):
        return None
    if any(value is None for value in bounds):
        msg = "min_lat, max_lat, min_lon, and max_lon must be provided together"
        raise ValueError(msg)
    safe_min_lat = _coerce_float(min_lat, field="min_lat")
    safe_max_lat = _coerce_float(max_lat, field="max_lat")
    safe_min_lon = _coerce_float(min_lon, field="min_lon")
    safe_max_lon = _coerce_float(max_lon, field="max_lon")
    if safe_min_lat > safe_max_lat:
        raise ValueError("min_lat must be less than or equal to max_lat")
    if safe_min_lon > safe_max_lon:
        raise ValueError("min_lon must be less than or equal to max_lon")

    lat_span = safe_max_lat - safe_min_lat
    lon_span = safe_max_lon - safe_min_lon
    lat_padding = max(grid_size_deg * 2, lat_span * 0.2)
    lon_padding = max(grid_size_deg * 2, lon_span * 0.2)
    return (
        safe_min_lat - lat_padding,
        safe_max_lat + lat_padding,
        safe_min_lon - lon_padding,
        safe_max_lon + lon_padding,
    )


def _point_in_bounds(
    point: dict[str, Any],
    bounds: tuple[float, float, float, float] | None,
) -> bool:
    if bounds is None:
        return True
    min_lat, max_lat, min_lon, max_lon = bounds
    lat = float(point["lat"])
    lon = float(point["lon"])
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def _percentile_cont(
    sorted_values: list[float] | list[int],
    percentile: float,
) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    clamped = max(0.0, min(1.0, percentile))
    index = clamped * (len(sorted_values) - 1)
    lower_index = math.floor(index)
    upper_index = math.ceil(index)
    lower = sorted_values[lower_index]
    upper = sorted_values[upper_index]
    if lower_index == upper_index:
        return lower
    return lower + (upper - lower) * (index - lower_index)


def _parse_optional_iso_date(raw_value: str | None) -> date | None:
    if raw_value is None or raw_value == "":
        return None
    return date.fromisoformat(raw_value)


def _normalize_heatmap_semantics(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "items": payload.get("items", []),
        "total": payload.get("total"),
        "zoom": payload.get("zoom"),
        "grid_size_deg": payload.get("grid_size_deg"),
        "max_points": payload.get("max_points"),
        "scale": payload.get("scale"),
    }


def _record_matches_filters(record: dict[str, Any], params: dict[str, Any]) -> bool:
    contract_date_from = _parse_optional_iso_date(params.get("contract_date_from"))
    contract_date_to = _parse_optional_iso_date(params.get("contract_date_to"))
    room_count = params.get("room_count")
    sqft_min = params.get("sqft_min")
    sqft_max = params.get("sqft_max")
    property_class = params.get("property_class")

    contract_date = _parse_optional_iso_date(record.get("contract_date"))
    if not matches_contract_date_range(contract_date, contract_date_from, contract_date_to):
        return False

    if room_count is not None and not matches_room_count(
        str(record.get("room_count_source_text", "")),
        int(room_count),
    ):
        return False

    size_sqft = record.get("size_sqft")
    if not matches_sqft_range(
        float(size_sqft) if isinstance(size_sqft, int | float) else None,
        float(sqft_min) if isinstance(sqft_min, int | float) else None,
        float(sqft_max) if isinstance(sqft_max, int | float) else None,
    ):
        return False

    return property_class is None or record.get("property_class") == property_class


def _aggregate_filterable_heatmap_records(
    *,
    params: dict[str, Any],
    sale_records: list[dict[str, Any]],
    rental_records: list[dict[str, Any]],
    as_of: str | None,
) -> dict[str, Any]:
    contract_date_from = _parse_optional_iso_date(params.get("contract_date_from"))
    contract_date_to = _parse_optional_iso_date(params.get("contract_date_to"))
    sqft_min = params.get("sqft_min")
    sqft_max = params.get("sqft_max")
    validation_error = validate_heatmap_filter_ranges(
        contract_date_from=contract_date_from,
        contract_date_to=contract_date_to,
        sqft_min=float(sqft_min) if isinstance(sqft_min, int | float) else None,
        sqft_max=float(sqft_max) if isinstance(sqft_max, int | float) else None,
    )
    if validation_error is not None:
        raise ValueError(validation_error)

    dataset = params.get("dataset", "all")
    if dataset == "sale":
        source_records = sale_records
    elif dataset == "rental":
        source_records = rental_records
    else:
        source_records = [*sale_records, *rental_records]

    zoom = _normalize_zoom(params.get("zoom"))
    max_points = _normalize_max_points(params.get("max_points"))
    grid_size_deg = _heatmap_grid_size_deg(zoom)
    viewport_bounds = _resolve_viewport_bounds(params, grid_size_deg)

    bucket_project_accumulators: dict[str, dict[str, dict[str, Any]]] = {}
    filtered_transactions = 0

    for record in source_records:
        if not _record_matches_filters(record, params):
            continue
        lat = record.get("lat")
        lon = record.get("lon")
        psf_signal = record.get("psf_signal")
        project = record.get("project")
        if not isinstance(lat, int | float):
            continue
        if not isinstance(lon, int | float):
            continue
        if not isinstance(psf_signal, int | float):
            continue
        if not isinstance(project, str) or project.strip() == "":
            continue

        filtered_transactions += 1
        lat_bucket = math.floor(float(lat) / grid_size_deg)
        lon_bucket = math.floor(float(lon) / grid_size_deg)
        bucket_key = f"{lat_bucket}:{lon_bucket}"

        project_accumulators = bucket_project_accumulators.setdefault(bucket_key, {})
        accumulator = project_accumulators.setdefault(
            project,
            {
                "project": project,
                "count": 0,
                "sum_lat": 0.0,
                "sum_lon": 0.0,
                "sum_psf": 0.0,
            },
        )
        accumulator["count"] += 1
        accumulator["sum_lat"] += float(lat)
        accumulator["sum_lon"] += float(lon)
        accumulator["sum_psf"] += float(psf_signal)

    aggregated_points: list[dict[str, Any]] = []
    for project_accumulators in bucket_project_accumulators.values():
        ranked = sorted(
            project_accumulators.values(),
            key=lambda candidate: (-int(candidate["count"]), str(candidate["project"])),
        )
        winner = ranked[0] if ranked else None
        if winner is None or int(winner["count"]) < 1:
            continue
        count = sum(int(candidate["count"]) for candidate in project_accumulators.values())
        sum_lat = sum(float(candidate["sum_lat"]) for candidate in project_accumulators.values())
        sum_lon = sum(float(candidate["sum_lon"]) for candidate in project_accumulators.values())
        sum_psf = sum(float(candidate["sum_psf"]) for candidate in project_accumulators.values())
        raw_psf_signal = sum_psf / count
        aggregated_points.append(
            {
                "project": str(winner["project"]),
                "lat": sum_lat / count,
                "lon": sum_lon / count,
                "psf_signal": round(raw_psf_signal * 100) / 100,
                "_raw_psf_signal": raw_psf_signal,
                "transaction_count": count,
            }
        )

    viewport_points = [
        point for point in aggregated_points if _point_in_bounds(point, viewport_bounds)
    ]
    ordered_points = sorted(
        viewport_points,
        key=lambda point: (
            -int(point["transaction_count"]),
            -float(point["_raw_psf_signal"]),
            str(point["project"]),
        ),
    )[:max_points]
    ordered_points = [
        {key: value for key, value in point.items() if key != "_raw_psf_signal"}
        for point in ordered_points
    ]

    psf_values = sorted(float(point["_raw_psf_signal"]) for point in aggregated_points)
    count_values = sorted(int(point["transaction_count"]) for point in aggregated_points)
    min_psf = psf_values[0] if psf_values else None
    max_psf = psf_values[-1] if psf_values else None
    min_count = count_values[0] if count_values else None
    max_count = count_values[-1] if count_values else None
    scale = None
    if None not in (min_psf, max_psf, min_count, max_count):
        assert min_count is not None
        assert max_count is not None
        median_count = _percentile_cont(count_values, 0.5)
        if median_count is None:
            median_count = float(min_count)
        scale = {
            "min_psf": min_psf,
            "lower_psf": _percentile_cont(psf_values, 0.1) or min_psf,
            "mid_psf": _percentile_cont(psf_values, 0.5) or min_psf,
            "upper_psf": _percentile_cont(psf_values, 0.9) or max_psf,
            "max_psf": max_psf,
            "min_count": int(min_count),
            "median_count": float(median_count),
            "max_count": int(max_count),
        }

    return {
        "items": ordered_points,
        "total": len(ordered_points),
        "zoom": zoom,
        "grid_size_deg": grid_size_deg,
        "max_points": max_points,
        "as_of": as_of,
        "scale": scale,
        "diagnostics": {
            "filtered_transactions": filtered_transactions,
            "filtered_transactions_with_psf": filtered_transactions,
            "resolved_transactions": filtered_transactions,
            "unresolved_transactions": 0,
            "resolved_project_keys": filtered_transactions,
            "unresolved_project_keys": 0,
            "unresolved_project_samples": [],
        },
    }


def _candidate_room_count(records: list[dict[str, Any]]) -> int | None:
    for room_count in range(1, 8):
        if any(
            matches_room_count(str(record.get("room_count_source_text", "")), room_count)
            for record in records
        ):
            return room_count
    return None


def _build_advanced_filter_params(
    *,
    dataset: str,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    if not records:
        raise AssertionError(f"Expected non-empty filterable records for dataset={dataset}")
    anchor = records[0]
    room_count = _candidate_room_count(records)
    params: dict[str, Any] = {
        "dataset": dataset,
        "zoom": 15,
        "max_points": 2000,
        "property_class": anchor.get("property_class"),
    }

    contract_date = anchor.get("contract_date")
    if isinstance(contract_date, str) and contract_date:
        params["contract_date_from"] = contract_date
        params["contract_date_to"] = contract_date

    if room_count is not None:
        params["room_count"] = room_count

    size_sqft = anchor.get("size_sqft")
    if isinstance(size_sqft, int | float):
        params["sqft_min"] = max(1.0, float(size_sqft) - 5.0)
        params["sqft_max"] = float(size_sqft) + 5.0

    # Relax in deterministic order until at least one record matches.
    if not any(_record_matches_filters(record, params) for record in records):
        params.pop("sqft_min", None)
        params.pop("sqft_max", None)
    if not any(_record_matches_filters(record, params) for record in records):
        params.pop("room_count", None)
    if not any(_record_matches_filters(record, params) for record in records):
        params.pop("contract_date_from", None)
        params.pop("contract_date_to", None)

    assert any(_record_matches_filters(record, params) for record in records)
    return params


def test_collect_mismatch_paths_tolerates_float_jitter() -> None:
    expected = {
        "scale": {
            "lower_psf": 136.67354595006708,
            "upper_psf": 1016.5145912613793,
        },
        "items": [
            {"lat": 1.3136616093383358, "lon": 103.80310652237573},
        ],
    }
    actual = {
        "scale": {
            "lower_psf": 136.67354595006758,
            "upper_psf": 1016.5145912613798,
        },
        "items": [
            {"lat": 1.3136616093383349, "lon": 103.80310652237577},
        ],
    }
    assert _collect_mismatch_paths(expected, actual) == []


def test_collect_mismatch_paths_still_flags_material_float_drift() -> None:
    expected = {"items": [{"lat": 1.3000000001}]}
    actual = {"items": [{"lat": 1.3001}]}
    assert _collect_mismatch_paths(expected, actual) == ["$.items[0].lat"]


async def test_residential_buildings_query_and_static_export_share_golden_output(
    db_session: AsyncSession,
    db_engine: AsyncEngine,
) -> None:
    db_session.add_all(
        [
            Property(
                canonical_name="Golden HDB",
                normalized_name_key="goldenhdb",
                address="1 Golden Street",
                lat=1.31,
                lon=103.81,
                district=12,
                resolution_status="verified",
                coordinate_source="registry",
                primary_source="shortlist",
                property_class="hdb",
                tenure="99-year leasehold",
                lease_commence_year=1990,
                lease_total_years=99,
            ),
            Property(
                canonical_name="Golden Private",
                normalized_name_key="goldenprivate",
                address="2 Golden Street",
                lat=1.32,
                lon=103.82,
                district=10,
                resolution_status="verified",
                coordinate_source="registry",
                primary_source="shortlist",
                property_class="private",
                tenure="Freehold",
            ),
            Property(
                canonical_name="Unmapped Property",
                normalized_name_key="unmappedproperty",
                resolution_status="unresolved",
                primary_source="shortlist",
                property_class="private",
            ),
        ]
    )
    await db_session.commit()

    query_payload = (
        await query_residential_buildings(
            db_session,
            ResidentialBuildingsQuery(),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
    ).model_dump(mode="json")
    session_factory = async_sessionmaker(
        bind=db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    datasets = await build_static_public_datasets(
        session_factory=session_factory,
        selected=("residential_listings",),
        as_of=None,
    )
    _path, static_payload, _metadata = datasets["residential_listings"]

    assert query_payload["bbox"] is None
    assert static_payload == {
        "items": query_payload["items"],
        "total": query_payload["total"],
    }
    assert "bbox" not in static_payload


async def test_static_public_gate_verifier_passes_for_exported_candidate(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    report = await verify_static_public_gates(
        db_session,
        output_dir=output_dir,
        checks=["contract", "parity"],
    )

    assert report.ok is True
    assert report.contract_diagnostics == []
    assert report.parity_diagnostics == []


async def test_static_public_gate_verifier_allows_publish_subset_without_filterable(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=[
            "heatmap",
            "heatmap_sale",
            "heatmap_rental",
            "heatmap_price_sale",
            "heatmap_price_rental",
            "heatmap_accessibility",
            "heatmap_accessibility_sale",
            "heatmap_accessibility_rental",
            "amenities",
            "residential_listings",
            "road_overlay",
            "transit_overlay",
            "transport_style",
            "geodata_freshness",
        ],
    )

    report = await verify_static_public_gates(
        db_session,
        output_dir=output_dir,
        checks=["contract", "parity"],
    )

    assert report.ok is True
    assert report.contract_diagnostics == []
    assert report.parity_diagnostics == []


async def test_static_public_gate_verifier_reports_route_query_and_field_drift(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    heatmap_path = _dataset_path_from_manifest(output_dir, "heatmap")
    payload = json.loads(heatmap_path.read_text(encoding="utf-8"))
    payload["max_points"] = 42
    _write_json(heatmap_path, payload)

    report = await verify_static_public_gates(
        db_session,
        output_dir=output_dir,
        checks=["parity"],
    )

    assert report.ok is False
    heatmap_diag = next(
        diagnostic
        for diagnostic in report.parity_diagnostics
        if diagnostic.dataset_key == "heatmap"
    )
    assert heatmap_diag.route_id == "/api/stats/transactions/heatmap"
    assert heatmap_diag.query_key == "dataset=all&max_points=2000&metric=psf&zoom=15"
    assert heatmap_diag.drift_origin == "snapshot_generation"
    assert "$.max_points" in heatmap_diag.mismatched_fields


async def test_static_public_gate_verifier_blocks_manifest_mapping_drift(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    heatmap_path = _dataset_path_from_manifest(output_dir, "heatmap")
    heatmap_path.unlink()

    report = await verify_static_public_gates(
        db_session,
        output_dir=output_dir,
        checks=["contract"],
    )

    assert report.ok is False
    heatmap_diag = next(
        diagnostic
        for diagnostic in report.contract_diagnostics
        if diagnostic.dataset_key == "heatmap"
    )
    assert heatmap_diag.route_id == "/api/stats/transactions/heatmap"
    assert heatmap_diag.query_key == "dataset=all&max_points=2000&metric=psf&zoom=15"
    assert heatmap_diag.drift_origin == "manifest_mapping"
    assert "$.datasets.heatmap.path" in heatmap_diag.mismatched_fields


async def test_static_public_gate_verifier_requires_explicit_baseline_updates(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    baseline_path = tmp_path / "parity-baseline.json"
    _write_json(
        baseline_path,
        {
            "version": 1,
            "scenarios": [],
        },
    )

    report = await verify_static_public_gates(
        db_session,
        output_dir=output_dir,
        checks=["parity"],
        baseline_path=baseline_path,
    )

    assert report.ok is False
    baseline_diag = report.parity_diagnostics[0]
    assert baseline_diag.route_id == "<baseline>"
    assert baseline_diag.dataset_key == "<matrix>"
    assert baseline_diag.drift_origin == "manifest_mapping"
    assert "Canonical parity matrix changed without baseline update" in baseline_diag.message


async def _seed_heatmap_fixtures(session: AsyncSession) -> None:
    """Seed canonical properties + transactions for heatmap parity tests."""
    properties = [
        Property(
            canonical_name="One Shenton",
            normalized_name_key="heatmaponeshenton",
            lat=1.2789,
            lon=103.8478,
            resolution_status="verified",
            coordinate_source="registry",
            primary_source="shortlist",
        ),
        Property(
            canonical_name="HDB Hub",
            normalized_name_key="heatmaphdbhub",
            lat=1.3326,
            lon=103.8474,
            resolution_status="inferred",
            coordinate_source="geocoded",
            primary_source="transaction_backfill",
        ),
        Property(
            canonical_name="Sunset Landed",
            normalized_name_key="heatmapsunsetlanded",
            lat=1.3576,
            lon=103.7674,
            resolution_status="verified",
            coordinate_source="registry",
            primary_source="shortlist",
        ),
    ]
    session.add_all(properties)
    await session.flush()

    transactions = [
        Transaction(
            property_id=properties[0].id,
            project="ONE-SHENTON",
            property_type="condo",
            size_sqft=850.0,
            psf=6.0,
            rent_sgd=5100.0,
            contract_date=datetime(2025, 1, 5),
            source="URA",
        ),
        Transaction(
            property_id=properties[0].id,
            project="One Shenton",
            property_type="condo",
            size_sqft=920.0,
            psf=7.0,
            rent_sgd=6440.0,
            contract_date=datetime(2025, 3, 10),
            source="URA",
        ),
        Transaction(
            property_id=properties[1].id,
            project="hdb-hub",
            property_type="hdb 3-room",
            housing_segment="hdb",
            size_sqft=700.0,
            psf=500.0,
            price_sgd=350000.0,
            contract_date=datetime(2025, 2, 1),
            source="URA",
            lease_total_years=99,
            lease_commence_year=1997,
        ),
        Transaction(
            property_id=properties[1].id,
            project="HDB Hub",
            property_type="hdb 4 room",
            housing_segment="hdb",
            size_sqft=900.0,
            psf=600.0,
            price_sgd=540000.0,
            contract_date=datetime(2025, 2, 15),
            source="URA",
            lease_total_years=99,
            lease_commence_year=1997,
        ),
        Transaction(
            property_id=properties[2].id,
            project="SUNSET-LANDED",
            property_type="terrace house",
            size_sqft=1800.0,
            psf=1300.0,
            price_sgd=2340000.0,
            contract_date=datetime(2025, 1, 20),
            source="URA",
        ),
    ]
    session.add_all(transactions)
    await session.commit()


async def test_static_public_filterable_advanced_heatmap_queries_match_full_mode(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    await _seed_heatmap_fixtures(db_session)
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    sale_payload = _dataset_payload_from_manifest(
        output_dir,
        dataset_key="heatmap_filterable_sale",
    )
    rental_payload = _dataset_payload_from_manifest(
        output_dir,
        dataset_key="heatmap_filterable_rental",
    )
    sale_records = list(sale_payload.get("items", []))
    rental_records = list(rental_payload.get("items", []))
    assert sale_records
    assert rental_records

    scenarios = [
        _build_advanced_filter_params(dataset="sale", records=sale_records),
        _build_advanced_filter_params(dataset="rental", records=rental_records),
    ]

    manifest = _manifest(output_dir)
    for params in scenarios:
        dataset_key = (
            "heatmap_filterable_sale"
            if params["dataset"] == "sale"
            else "heatmap_filterable_rental"
        )
        as_of = manifest["datasets"].get(dataset_key, {}).get("revision", {}).get("as_of")
        static_payload = _aggregate_filterable_heatmap_records(
            params=params,
            sale_records=sale_records,
            rental_records=rental_records,
            as_of=as_of if isinstance(as_of, str) else None,
        )
        full_payload = (
            await query_transaction_heatmap(
                db_session,
                get_settings(),
                TransactionHeatmapQuery(
                    contract_date_from=_parse_optional_iso_date(params.get("contract_date_from")),
                    contract_date_to=_parse_optional_iso_date(params.get("contract_date_to")),
                    room_count=(
                        int(params["room_count"]) if params.get("room_count") is not None else None
                    ),
                    sqft_min=(
                        float(params["sqft_min"]) if params.get("sqft_min") is not None else None
                    ),
                    sqft_max=(
                        float(params["sqft_max"]) if params.get("sqft_max") is not None else None
                    ),
                    property_class=params.get("property_class"),
                    dataset=params["dataset"],
                    zoom=int(params["zoom"]),
                    max_points=int(params["max_points"]),
                ),
            )
        ).model_dump(mode="json")
        mismatches = _collect_mismatch_paths(
            _normalize_heatmap_semantics(full_payload),
            _normalize_heatmap_semantics(static_payload),
        )
        assert mismatches == [], (
            f"advanced heatmap parity drift for dataset={params['dataset']}: "
            f"{params} mismatches={mismatches}"
        )


async def test_static_public_bootstrap_budget_summary_tracks_chunk_artifacts(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    await _seed_heatmap_fixtures(db_session)
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    manifest = _manifest(output_dir)
    datasets = manifest.get("datasets")
    assert isinstance(datasets, dict)
    bootstrap_dataset_entry = datasets.get("heatmap_bootstrap")
    assert isinstance(bootstrap_dataset_entry, dict)
    bootstrap_dataset_path = bootstrap_dataset_entry.get("path")
    assert isinstance(bootstrap_dataset_path, str) and bootstrap_dataset_path

    bootstrap_revision_prefix = Path()
    bootstrap_dataset_parts = Path(bootstrap_dataset_path).parts
    if len(bootstrap_dataset_parts) >= 2 and bootstrap_dataset_parts[0] == "revisions":
        bootstrap_revision_prefix = Path(bootstrap_dataset_parts[0], bootstrap_dataset_parts[1])

    bootstrap_payload = _dataset_payload_from_manifest(
        output_dir,
        dataset_key="heatmap_bootstrap",
    )
    budgets = bootstrap_payload.get("budgets")
    assert isinstance(budgets, dict)
    max_chunk_bytes = budgets.get("max_chunk_bytes")
    max_startup_bytes = budgets.get("max_startup_bytes")
    assert isinstance(max_chunk_bytes, int) and max_chunk_bytes > 0
    assert isinstance(max_startup_bytes, int) and max_startup_bytes > 0

    startup_dataset_keys = ("heatmap", "heatmap_sale", "heatmap_rental", "heatmap_bootstrap")
    expected_startup_bytes = 0
    for dataset_key in startup_dataset_keys:
        entry = datasets.get(dataset_key)
        if not isinstance(entry, dict):
            continue
        bytes_value = entry.get("bytes")
        assert isinstance(bytes_value, int), f"manifest bytes missing for {dataset_key}"
        expected_startup_bytes += bytes_value

    revision = bootstrap_dataset_entry.get("revision")
    assert isinstance(revision, dict)
    startup_bytes = revision.get("startup_bytes")
    startup_budget_bytes = revision.get("startup_budget_bytes")
    assert isinstance(startup_bytes, int)
    assert isinstance(startup_budget_bytes, int)
    assert startup_budget_bytes == max_startup_bytes
    assert startup_bytes == expected_startup_bytes
    assert startup_bytes <= startup_budget_bytes, (
        "bootstrap startup bytes exceeded budget: "
        f"startup_bytes={startup_bytes} startup_budget_bytes={startup_budget_bytes}"
    )

    chunks = bootstrap_payload.get("chunks")
    assert isinstance(chunks, list) and chunks
    for chunk in chunks:
        assert isinstance(chunk, dict)
        chunk_key = chunk.get("chunk_key")
        assert isinstance(chunk_key, str) and chunk_key
        artifacts = chunk.get("artifacts")
        assert isinstance(artifacts, dict), f"missing artifacts for chunk {chunk_key}"
        for variant in ("gzip",):
            artifact = artifacts.get(variant)
            assert isinstance(artifact, dict), f"missing {variant} artifact for chunk {chunk_key}"
            artifact_bytes = artifact.get("bytes")
            artifact_path = artifact.get("path")
            assert isinstance(artifact_bytes, int), (
                f"missing byte-size metadata for chunk {chunk_key} {variant}"
            )
            assert isinstance(artifact_path, str) and artifact_path, (
                f"missing path metadata for chunk {chunk_key} {variant}"
            )
            assert artifact_bytes <= max_chunk_bytes, (
                "bootstrap chunk exceeded budget: "
                f"chunk={chunk_key} variant={variant} bytes={artifact_bytes} "
                f"max_chunk_bytes={max_chunk_bytes}"
            )
            artifact_relative_path = Path(artifact_path)
            if (
                len(artifact_relative_path.parts) >= 2
                and artifact_relative_path.parts[0] == "revisions"
            ):
                artifact_file = output_dir / artifact_relative_path
            else:
                artifact_file = output_dir / bootstrap_revision_prefix / artifact_relative_path
            assert artifact_file.is_file(), (
                f"missing chunk artifact file for chunk {chunk_key} {variant}: {artifact_file}"
            )
            assert artifact_file.stat().st_size == artifact_bytes, (
                f"chunk artifact size mismatch for chunk {chunk_key} {variant}: "
                f"manifest_bytes={artifact_bytes} file_bytes={artifact_file.stat().st_size}"
            )

    checker = subprocess.run(
        [
            sys.executable,
            "scripts/check_static_public_bootstrap_budgets.py",
            "--output-dir",
            str(output_dir),
        ],
        cwd=Path(__file__).resolve().parents[2],
        check=False,
        capture_output=True,
        text=True,
    )
    assert checker.returncode == 0, checker.stdout + checker.stderr
    assert "largest chunk artifact:" in checker.stdout


async def test_public_map_verify_cli_runs_parity_check_inside_session_scope(
    monkeypatch,
    tmp_path: Path,
) -> None:
    scope = {"active": False}

    class _FakeFactory:
        kw: ClassVar[dict[str, object]] = {"bind": object()}

    async def _fake_init_db(_bind: object) -> None:
        return None

    async def _fake_get_session():
        scope["active"] = True
        try:
            yield object()
        finally:
            scope["active"] = False

    async def _fake_verify(
        session,
        *,
        output_dir: Path,
        checks: list[Literal["contract", "parity"]],
        baseline_path: Path,
        update_baseline: bool,
    ) -> VerificationReport:
        assert session is not None
        assert scope["active"] is True
        return VerificationReport(
            checks=checks,
            contract_diagnostics=[],
            parity_diagnostics=[],
        )

    monkeypatch.setattr("main.public_export.verify._get_session_factory", lambda: _FakeFactory())
    monkeypatch.setattr("main.public_export.verify.init_db", _fake_init_db)
    monkeypatch.setattr("main.public_export.verify.get_session", _fake_get_session)
    monkeypatch.setattr("main.public_export.verify.verify_static_public_gates", _fake_verify)

    report_path = tmp_path / "report.json"
    args = argparse.Namespace(
        output_dir=tmp_path,
        check=["parity"],
        baseline=tmp_path / "baseline.json",
        update_baseline=False,
        report_json=report_path,
    )
    exit_code = await _run(args)
    assert exit_code == 0
    assert report_path.is_file()
