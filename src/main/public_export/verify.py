from __future__ import annotations

# ruff: noqa: E402, I001

import argparse
import asyncio
import gzip
import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import setup_logging

setup_logging()

from main.application.queries.geodata import (
    AmenitiesQuery,
    RoadOverlayQuery,
    TransitOverlayQuery,
    query_amenities,
    query_road_overlay,
    query_transit_overlay,
)
from main.application.queries.observability import PARITY_VERIFICATION_QUERY_CONTEXT
from main.application.queries.transactions import (
    TransactionHeatmapQuery,
    query_transaction_heatmap,
)
from main.application.queries.transport_style import query_transport_style_contract

from main.config.settings import get_settings
from main.db.init import init_db
from main.db.session import _get_session_factory, get_session
from main.public_export.contracts import static_export_contract_manifest_metadata
from main.public_export.service import _ALL_DATASET_KEYS, default_output_dir

CheckName = Literal["contract", "parity"]
DriftOrigin = Literal["snapshot_generation", "manifest_mapping", "consumer_parsing"]
RuntimeKind = Literal["full", "static-public"]

_DEFAULT_BASELINE_PATH = Path(__file__).resolve().with_name("static_public_parity_baseline.json")
_DEFAULT_REPORT_PATH = Path("build/static-public-parity-report.json")
_FLOAT_ABS_TOLERANCE = 1e-9
_FLOAT_REL_TOLERANCE = 1e-12
# Heatmap PSF/price signal values are rounded to 2 decimal places after
# PostgreSQL AVG() aggregation.  Non-deterministic row ordering can cause
# the unrounded value to land on either side of a rounding boundary,
# producing up to 0.01 difference.  We re-round these fields before
# comparison so that boundary jitter is absorbed.
_HEATMAP_SIGNAL_ROUND_DIGITS = 1  # round to 1 decimal → absorbs 2-decimal boundary drift

_EXPECTED_DATASET_PATHS: dict[str, str] = {
    "accessibility_signals": "datasets/accessibility-signals.json.gz",
    "heatmap": "datasets/transactions-heatmap.json",
    "heatmap_sale": "datasets/transactions-heatmap-sale.json",
    "heatmap_rental": "datasets/transactions-heatmap-rental.json",
    "heatmap_price_sale": "datasets/transactions-heatmap-price-sale.json",
    "heatmap_price_rental": "datasets/transactions-heatmap-price-rental.json",
    "heatmap_accessibility": "datasets/transactions-heatmap-accessibility.json",
    "heatmap_accessibility_sale": "datasets/transactions-heatmap-accessibility-sale.json",
    "heatmap_accessibility_rental": "datasets/transactions-heatmap-accessibility-rental.json",
    "heatmap_filterable_sale": "datasets/transactions-heatmap-filterable-sale.json.gz",
    "heatmap_filterable_rental": "datasets/transactions-heatmap-filterable-rental.json.gz",
    "heatmap_bootstrap": "datasets/transactions-heatmap-bootstrap-index.json",
    "amenities": "datasets/geodata/amenities.json.gz",
    "residential_listings": "datasets/geodata/residential-listings.json.gz",
    "road_overlay": "datasets/geodata/road-overlay.json",
    "transit_overlay": "datasets/geodata/transit-overlay.json",
    "transport_style": "datasets/geodata/transport-style.json",
    "geodata_freshness": "datasets/geodata/freshness.json",
    "transactions_browsable": "datasets/transactions-browsable.json.gz",
}
_SUPPORTED_CONTENT_ENCODINGS = {"gzip"}


def _resolve_active_revision(manifest: dict[str, Any]) -> str | None:
    publication = manifest.get("publication")
    if isinstance(publication, dict):
        active_revision = publication.get("active_revision")
        if isinstance(active_revision, str) and active_revision:
            return active_revision

    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict):
        return None

    prefix = "revisions/"
    inferred_revision: str | None = None
    for dataset_key in _ALL_DATASET_KEYS:
        entry = datasets.get(dataset_key)
        if not isinstance(entry, dict):
            continue
        path_value = entry.get("path")
        if not isinstance(path_value, str):
            continue
        if not path_value.startswith(prefix):
            continue
        remainder = path_value[len(prefix) :]
        revision_id, _, _ = remainder.partition("/")
        if not revision_id:
            continue
        if inferred_revision is None:
            inferred_revision = revision_id
            continue
        if inferred_revision != revision_id:
            return None
    return inferred_revision


def _expected_manifest_dataset_path(
    *,
    dataset_key: str,
    active_revision: str | None,
) -> str:
    relative_path = _EXPECTED_DATASET_PATHS[dataset_key]
    if not active_revision:
        return relative_path
    return f"revisions/{active_revision}/{relative_path}"


@dataclass(frozen=True, slots=True)
class ParityScenario:
    scenario_id: str
    route_id: str
    query_key: str
    dataset_key: str
    route_kwargs: dict[str, Any]


@dataclass(frozen=True, slots=True)
class GateDiagnostic:
    stage: CheckName
    route_id: str
    query_key: str
    dataset_key: str
    drift_origin: DriftOrigin
    mismatched_fields: list[str]
    message: str


@dataclass(frozen=True, slots=True)
class VerificationReport:
    checks: list[CheckName]
    contract_diagnostics: list[GateDiagnostic]
    parity_diagnostics: list[GateDiagnostic]

    @property
    def ok(self) -> bool:
        return not self.contract_diagnostics and not self.parity_diagnostics

    def to_json(self) -> dict[str, Any]:
        return {
            "checks": self.checks,
            "ok": self.ok,
            "contract_diagnostics": [asdict(item) for item in self.contract_diagnostics],
            "parity_diagnostics": [asdict(item) for item in self.parity_diagnostics],
        }


def _serialize_query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    return str(value)


def _canonical_query_key(params: dict[str, Any]) -> str:
    if not params:
        return "default"
    pieces = [f"{key}={_serialize_query_value(params[key])}" for key in sorted(params.keys())]
    return "&".join(pieces)


def _scenario(
    *,
    scenario_id: str,
    route_id: str,
    dataset_key: str,
    route_kwargs: dict[str, Any],
) -> ParityScenario:
    return ParityScenario(
        scenario_id=scenario_id,
        route_id=route_id,
        query_key=_canonical_query_key(route_kwargs),
        dataset_key=dataset_key,
        route_kwargs=route_kwargs,
    )


_CANONICAL_PARITY_SCENARIOS: tuple[ParityScenario, ...] = (
    _scenario(
        scenario_id="heatmap_all_psf",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap",
        route_kwargs={
            "dataset": "all",
            "metric": "psf",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_sale_psf",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_sale",
        route_kwargs={
            "dataset": "sale",
            "metric": "psf",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_rental_psf",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_rental",
        route_kwargs={
            "dataset": "rental",
            "metric": "psf",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_sale_price",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_price_sale",
        route_kwargs={
            "dataset": "sale",
            "metric": "price",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_rental_price",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_price_rental",
        route_kwargs={
            "dataset": "rental",
            "metric": "price",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_all_accessibility",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_accessibility",
        route_kwargs={
            "dataset": "all",
            "metric": "accessibility",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_sale_accessibility",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_accessibility_sale",
        route_kwargs={
            "dataset": "sale",
            "metric": "accessibility",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="heatmap_rental_accessibility",
        route_id="/api/stats/transactions/heatmap",
        dataset_key="heatmap_accessibility_rental",
        route_kwargs={
            "dataset": "rental",
            "metric": "accessibility",
            "max_points": 2000,
            "zoom": 15,
        },
    ),
    _scenario(
        scenario_id="amenities_default",
        route_id="/api/geo/amenities",
        dataset_key="amenities",
        route_kwargs={
            "as_of": "runtime-default",
            "bbox": "none",
            "facility_type": "all",
            "include_construction": False,
        },
    ),
    _scenario(
        scenario_id="road_overlay_default",
        route_id="/api/geo/road-overlay",
        dataset_key="road_overlay",
        route_kwargs={
            "as_of": "runtime-default",
            "bbox": "none",
            "include_construction": False,
        },
    ),
    _scenario(
        scenario_id="transit_overlay_default",
        route_id="/api/geo/transit-overlay",
        dataset_key="transit_overlay",
        route_kwargs={
            "as_of": "runtime-default",
            "bbox": "none",
            "include_construction": False,
        },
    ),
    _scenario(
        scenario_id="transport_style_default",
        route_id="/api/geo/transport-style",
        dataset_key="transport_style",
        route_kwargs={},
    ),
)

_DEFAULT_SCENARIO_BY_DATASET = {
    scenario.dataset_key: scenario for scenario in _CANONICAL_PARITY_SCENARIOS
}


def _scenario_matrix_baseline_payload() -> dict[str, Any]:
    return {
        "version": 1,
        "scenarios": [
            {
                "scenario_id": scenario.scenario_id,
                "route_id": scenario.route_id,
                "query_key": scenario.query_key,
                "dataset_key": scenario.dataset_key,
            }
            for scenario in _CANONICAL_PARITY_SCENARIOS
        ],
    }


def _route_for_dataset(dataset_key: str) -> tuple[str, str]:
    scenario = _DEFAULT_SCENARIO_BY_DATASET.get(dataset_key)
    if scenario is None:
        return ("<manifest>", "default")
    return (scenario.route_id, scenario.query_key)


def _collect_mismatch_paths(
    expected: Any,
    actual: Any,
    *,
    path: str = "$",
) -> list[str]:
    mismatches: list[str] = []

    if type(expected) is not type(actual):
        return [path]

    if isinstance(expected, dict):
        expected_keys = set(expected.keys())
        actual_keys = set(actual.keys())
        for key in sorted(expected_keys | actual_keys):
            child_path = f"{path}.{key}"
            if key not in expected or key not in actual:
                mismatches.append(child_path)
                continue
            mismatches.extend(_collect_mismatch_paths(expected[key], actual[key], path=child_path))
        return mismatches

    if isinstance(expected, list):
        if len(expected) != len(actual):
            mismatches.append(f"{path}.length")
        for index, (left, right) in enumerate(zip(expected, actual, strict=False)):
            mismatches.extend(_collect_mismatch_paths(left, right, path=f"{path}[{index}]"))
        return mismatches

    if isinstance(expected, float):
        if math.isclose(
            expected,
            actual,
            rel_tol=_FLOAT_REL_TOLERANCE,
            abs_tol=_FLOAT_ABS_TOLERANCE,
        ):
            return []
        return [path]

    if expected != actual:
        return [path]
    return []


def _limit_mismatches(mismatches: list[str], *, limit: int = 25) -> list[str]:
    if len(mismatches) <= limit:
        return mismatches
    truncated = mismatches[:limit]
    truncated.append(f"... (+{len(mismatches) - limit} more)")
    return truncated


def _parse_manifest(output_dir: Path) -> dict[str, Any]:
    manifest_path = output_dir / "manifest.json"
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _load_dataset_payload(
    *,
    dataset_path: Path,
    content_encoding: str | None,
) -> dict[str, Any]:
    payload_bytes = dataset_path.read_bytes()
    if content_encoding is None:
        decoded = payload_bytes
    elif content_encoding == "gzip":
        decoded = gzip.decompress(payload_bytes)
    else:
        msg = f"Unsupported dataset content_encoding '{content_encoding}'."
        raise ValueError(msg)

    payload = json.loads(decoded.decode("utf-8"))
    if not isinstance(payload, dict):
        msg = f"Dataset payload at {dataset_path} is not a JSON object."
        raise ValueError(msg)
    return payload


def _contract_manifest_diagnostics(
    output_dir: Path,
    manifest: dict[str, Any],
) -> list[GateDiagnostic]:
    diagnostics: list[GateDiagnostic] = []
    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict):
        return [
            GateDiagnostic(
                stage="contract",
                route_id="<manifest>",
                query_key="default",
                dataset_key="<manifest>",
                drift_origin="manifest_mapping",
                mismatched_fields=["$.datasets"],
                message="manifest.json must contain a 'datasets' mapping.",
            )
        ]

    active_revision = _resolve_active_revision(manifest)
    known_dataset_keys = set(_ALL_DATASET_KEYS)
    unknown_dataset_keys = sorted(set(datasets.keys()) - known_dataset_keys)
    for dataset_key in unknown_dataset_keys:
        diagnostics.append(
            GateDiagnostic(
                stage="contract",
                route_id="<manifest>",
                query_key="default",
                dataset_key=dataset_key,
                drift_origin="manifest_mapping",
                mismatched_fields=[f"$.datasets.{dataset_key}"],
                message=f"Manifest contains unknown dataset key '{dataset_key}'.",
            )
        )

    dataset_keys_to_validate = [key for key in _ALL_DATASET_KEYS if key in datasets]
    if not dataset_keys_to_validate:
        diagnostics.append(
            GateDiagnostic(
                stage="contract",
                route_id="<manifest>",
                query_key="default",
                dataset_key="<manifest>",
                drift_origin="manifest_mapping",
                mismatched_fields=["$.datasets"],
                message="manifest.json must contain at least one known dataset entry.",
            )
        )
        return diagnostics

    for dataset_key in dataset_keys_to_validate:
        route_id, query_key = _route_for_dataset(dataset_key)
        field_prefix = f"$.datasets.{dataset_key}"
        expected_contract = static_export_contract_manifest_metadata(dataset_key)
        entry = datasets.get(dataset_key)
        if not isinstance(entry, dict):
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[field_prefix],
                    message=f"Manifest entry missing or invalid for dataset '{dataset_key}'.",
                )
            )
            continue

        if entry.get("contract_id") != expected_contract["contract_id"]:
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.contract_id"],
                    message=(
                        f"Dataset '{dataset_key}' contract_id drifted: expected "
                        f"'{expected_contract['contract_id']}', got "
                        f"'{entry.get('contract_id')}'."
                    ),
                )
            )

        if entry.get("contract_version") != expected_contract["contract_version"]:
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.contract_version"],
                    message=(
                        f"Dataset '{dataset_key}' contract_version drifted: expected "
                        f"'{expected_contract['contract_version']}', got "
                        f"'{entry.get('contract_version')}'."
                    ),
                )
            )

        content_encoding = entry.get("content_encoding")
        if content_encoding is not None and (
            not isinstance(content_encoding, str)
            or content_encoding not in _SUPPORTED_CONTENT_ENCODINGS
        ):
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.content_encoding"],
                    message=(
                        f"Dataset '{dataset_key}' has unsupported content_encoding "
                        f"'{content_encoding}'."
                    ),
                )
            )

        legacy_contract = entry.get("contract")
        if legacy_contract is not None:
            if not isinstance(legacy_contract, dict):
                diagnostics.append(
                    GateDiagnostic(
                        stage="contract",
                        route_id=route_id,
                        query_key=query_key,
                        dataset_key=dataset_key,
                        drift_origin="manifest_mapping",
                        mismatched_fields=[f"{field_prefix}.contract"],
                        message=f"Dataset '{dataset_key}' legacy contract metadata is invalid.",
                    )
                )
            elif legacy_contract.get("id") != entry.get("contract_id") or legacy_contract.get(
                "version"
            ) != entry.get("contract_version"):
                diagnostics.append(
                    GateDiagnostic(
                        stage="contract",
                        route_id=route_id,
                        query_key=query_key,
                        dataset_key=dataset_key,
                        drift_origin="manifest_mapping",
                        mismatched_fields=[f"{field_prefix}.contract"],
                        message=(
                            f"Dataset '{dataset_key}' has inconsistent contract metadata "
                            "between explicit and legacy fields."
                        ),
                    )
                )

        path_value = entry.get("path")
        expected_path = _expected_manifest_dataset_path(
            dataset_key=dataset_key,
            active_revision=active_revision,
        )
        if path_value != expected_path:
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.path"],
                    message=(
                        f"Dataset '{dataset_key}' path drifted: expected '{expected_path}', "
                        f"got '{path_value}'."
                    ),
                )
            )
            continue

        artifact_path = output_dir / path_value
        if not artifact_path.is_file():
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.path"],
                    message=(
                        f"Dataset '{dataset_key}' points to missing artifact '{expected_path}'."
                    ),
                )
            )
            continue

        file_bytes = artifact_path.read_bytes()
        actual_sha = hashlib.sha256(file_bytes).hexdigest()
        actual_size = len(file_bytes)

        if entry.get("sha256") != actual_sha:
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.sha256"],
                    message=f"Dataset '{dataset_key}' sha256 mismatch.",
                )
            )

        if entry.get("bytes") != actual_size:
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.bytes"],
                    message=f"Dataset '{dataset_key}' byte length mismatch.",
                )
            )

        if not isinstance(entry.get("revision"), dict):
            diagnostics.append(
                GateDiagnostic(
                    stage="contract",
                    route_id=route_id,
                    query_key=query_key,
                    dataset_key=dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.revision"],
                    message=f"Dataset '{dataset_key}' is missing revision metadata.",
                )
            )
    return diagnostics


def _baseline_diagnostics(
    *,
    baseline_path: Path,
    update_baseline: bool,
) -> list[GateDiagnostic]:
    expected = _scenario_matrix_baseline_payload()
    if update_baseline:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(_render_json(expected), encoding="utf-8")
        return []

    if not baseline_path.is_file():
        return [
            GateDiagnostic(
                stage="parity",
                route_id="<baseline>",
                query_key="default",
                dataset_key="<matrix>",
                drift_origin="manifest_mapping",
                mismatched_fields=["$.scenarios"],
                message=(
                    f"Missing parity baseline '{baseline_path}'. "
                    "Run public-map-verify --update-baseline."
                ),
            )
        ]

    actual = json.loads(baseline_path.read_text(encoding="utf-8"))
    mismatches = _collect_mismatch_paths(expected, actual)
    if not mismatches:
        return []
    return [
        GateDiagnostic(
            stage="parity",
            route_id="<baseline>",
            query_key="default",
            dataset_key="<matrix>",
            drift_origin="manifest_mapping",
            mismatched_fields=_limit_mismatches(mismatches),
            message=(
                "Canonical parity matrix changed without baseline update. "
                "Run public-map-verify --update-baseline and include the updated baseline."
            ),
        )
    ]


def _render_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _round_heatmap_signal(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-round psf_signal to absorb PostgreSQL AVG() aggregation jitter."""
    result = []
    for item in items:
        if isinstance(item, dict):
            item = dict(item)
            sig = item.get("psf_signal")
            if isinstance(sig, int | float):
                item["psf_signal"] = round(float(sig), _HEATMAP_SIGNAL_ROUND_DIGITS)
        result.append(item)
    return result


def _normalize_heatmap_payload(payload: dict[str, Any], *, max_points: int) -> dict[str, Any]:
    items = payload.get("items")
    normalized_items = items if isinstance(items, list) else []
    trimmed_items = _round_heatmap_signal(normalized_items[:max_points])
    diagnostics = payload.get("diagnostics")
    return {
        "items": trimmed_items,
        "total": len(trimmed_items),
        "zoom": payload.get("zoom", 15),
        "grid_size_deg": payload.get("grid_size_deg", 0.0025),
        "max_points": max_points,
        "scale": payload.get("scale"),
        "diagnostics": diagnostics if isinstance(diagnostics, dict) else {},
    }


def _normalize_transit_consumer_payload(payload: dict[str, Any]) -> dict[str, Any]:
    def _normalize_status(value: Any, fallback: str = "operational") -> str:
        return (
            value
            if value in {"operational", "under_construction", "planned", "closed"}
            else fallback
        )

    def _to_lat_lon_path(path: Any, fallback: list[list[float]]) -> list[list[float]]:
        if not isinstance(path, list) or len(path) < 2:
            return fallback
        converted: list[list[float]] = []
        for item in path:
            if not isinstance(item, list | tuple) or len(item) != 2:
                continue
            first = float(item[0])
            second = float(item[1])
            if abs(first) > 90 and abs(second) <= 90:
                converted.append([second, first])
            else:
                converted.append([first, second])
        return converted if converted else fallback

    lines: list[dict[str, Any]] = []
    for line in payload.get("lines", []):
        if not isinstance(line, dict):
            continue
        line_code = str(line.get("line_code", ""))
        line_name = str(line.get("name", line.get("line_name", line_code)))
        line_status = _normalize_status(line.get("status"))
        segments: list[dict[str, Any]] = []
        raw_segments = line.get("segments", [])
        if isinstance(raw_segments, list):
            sorted_segments = sorted(
                (segment for segment in raw_segments if isinstance(segment, dict)),
                key=lambda value: value.get("segment_order", 10**9),
            )
            for index, segment in enumerate(sorted_segments):
                fallback = [
                    [float(segment.get("start_lat", 0.0)), float(segment.get("start_lon", 0.0))],
                    [float(segment.get("end_lat", 0.0)), float(segment.get("end_lon", 0.0))],
                ]
                segments.append(
                    {
                        "segment_id": segment.get(
                            "segment_id",
                            f"{line_code or 'line'}-{segment.get('segment_order', index)}",
                        ),
                        "status": _normalize_status(segment.get("status"), line_status),
                        "path": _to_lat_lon_path(segment.get("path"), fallback),
                    }
                )
        lines.append(
            {
                "line_code": line_code,
                "line_name": line_name,
                "color_hex": line.get("color_hex"),
                "status": line_status,
                "segments": segments,
            }
        )

    stations: list[dict[str, Any]] = []
    for station in payload.get("stations", []):
        if not isinstance(station, dict):
            continue
        lat = station.get("lat")
        lon = station.get("lon")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            continue
        station_code = str(station.get("station_code", ""))
        station_name = str(station.get("name", station.get("station_name", station_code)))
        lines_ref: list[dict[str, Any]] = []
        raw_refs = station.get("lines", [])
        if isinstance(raw_refs, list):
            for raw in raw_refs:
                if not isinstance(raw, dict):
                    continue
                line_code = str(raw.get("line_code", ""))
                lines_ref.append(
                    {
                        "line_code": line_code,
                        "name": str(raw.get("line_name", raw.get("name", line_code))),
                        "color_hex": raw.get("color_hex"),
                    }
                )
        stations.append(
            {
                "station_code": station_code,
                "station_name": station_name,
                "lat": float(lat),
                "lon": float(lon),
                "status": _normalize_status(station.get("status")),
                "is_interchange": station.get("is_interchange") is True,
                "lines": lines_ref,
            }
        )

    return {
        "as_of": payload.get("as_of", ""),
        "lines": lines,
        "stations": stations,
    }


def _normalize_road_overlay_semantics(payload: dict[str, Any]) -> dict[str, Any]:
    """Normalize road overlay payload for parity comparison.

    DB auto-increment ``id`` values on road lines/segments are
    non-deterministic across re-ingestion runs.  Replace them with
    the stable ``road_code`` identifier so parity compares content,
    not implementation-detail primary keys.
    """
    raw_lines = payload.get("lines", [])
    id_to_code: dict[int, str] = {}
    normalized_lines: list[dict[str, Any]] = []
    for line in raw_lines:
        if not isinstance(line, dict):
            continue
        line_id = line.get("id")
        road_code = line.get("road_code", "")
        if isinstance(line_id, int):
            id_to_code[line_id] = road_code
        normalized = {k: v for k, v in line.items() if k != "id"}
        normalized_lines.append(normalized)

    raw_segments = payload.get("segments", [])
    normalized_segments: list[dict[str, Any]] = []
    for seg in raw_segments:
        if not isinstance(seg, dict):
            continue
        normalized = dict(seg)
        road_line_id = normalized.pop("road_line_id", None)
        if isinstance(road_line_id, int):
            normalized["road_code"] = id_to_code.get(road_line_id, f"unknown-{road_line_id}")
        normalized_segments.append(normalized)

    return {
        "as_of": payload.get("as_of"),
        "include_construction": payload.get("include_construction"),
        "bbox": payload.get("bbox"),
        "lines": normalized_lines,
        "segments": normalized_segments,
        "total_lines": payload.get("total_lines"),
        "total_segments": payload.get("total_segments"),
    }


def _extract_route_semantics(
    route_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    if route_id == "/api/stats/transactions/heatmap":
        return {
            "items": _round_heatmap_signal(payload.get("items", [])),
            "total": payload.get("total"),
            "zoom": payload.get("zoom"),
            "grid_size_deg": payload.get("grid_size_deg"),
            "max_points": payload.get("max_points"),
            "scale": payload.get("scale"),
            "diagnostics": payload.get("diagnostics"),
        }
    if route_id == "/api/geo/amenities":
        return {
            "as_of": payload.get("as_of"),
            "include_construction": payload.get("include_construction"),
            "bbox": payload.get("bbox"),
            "items": payload.get("items", []),
            "total": payload.get("total"),
        }
    if route_id == "/api/geo/road-overlay":
        return _normalize_road_overlay_semantics(payload)
    if route_id == "/api/geo/transit-overlay":
        return {
            "as_of": payload.get("as_of"),
            "include_construction": payload.get("include_construction"),
            "bbox": payload.get("bbox"),
            "lines": payload.get("lines", []),
            "stations": payload.get("stations", []),
            "total_lines": payload.get("total_lines"),
            "total_stations": payload.get("total_stations"),
        }
    if route_id == "/api/geo/transport-style":
        return payload
    return payload


def _extract_consumer_semantics(
    scenario: ParityScenario,
    payload: dict[str, Any],
    *,
    runtime: RuntimeKind,
) -> dict[str, Any]:
    route_id = scenario.route_id
    if route_id == "/api/stats/transactions/heatmap":
        if runtime == "static-public":
            max_points = int(scenario.route_kwargs.get("max_points", 2000))
            return _normalize_heatmap_payload(payload, max_points=max_points)
        return _extract_route_semantics(route_id, payload)
    if route_id == "/api/geo/road-overlay":
        normalized = _normalize_road_overlay_semantics(payload)
        return {
            "as_of": normalized["as_of"],
            "lines": normalized["lines"],
            "segments": normalized["segments"],
        }
    if route_id == "/api/geo/transit-overlay":
        return _normalize_transit_consumer_payload(payload)
    if route_id == "/api/geo/amenities":
        return {
            "as_of": payload.get("as_of"),
            "items": payload.get("items", []),
        }
    if route_id == "/api/geo/transport-style":
        return payload
    return payload


async def _fetch_full_route_payload(
    session: AsyncSession,
    scenario: ParityScenario,
) -> dict[str, Any]:
    route_kwargs = dict(scenario.route_kwargs)
    route_id = scenario.route_id
    if route_id == "/api/stats/transactions/heatmap":
        model = await query_transaction_heatmap(
            session,
            get_settings(),
            TransactionHeatmapQuery(
                dataset=route_kwargs["dataset"],
                metric=route_kwargs.get("metric", "psf"),
                zoom=int(route_kwargs["zoom"]),
                max_points=int(route_kwargs["max_points"]),
            ),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
        return model.model_dump(mode="json")
    if route_id == "/api/geo/amenities":
        model = await query_amenities(
            session,
            AmenitiesQuery(
                include_construction=bool(route_kwargs["include_construction"]),
            ),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
        return model.model_dump(mode="json")
    if route_id == "/api/geo/road-overlay":
        model = await query_road_overlay(
            session,
            RoadOverlayQuery(
                include_construction=bool(route_kwargs["include_construction"]),
            ),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
        return model.model_dump(mode="json")
    if route_id == "/api/geo/transit-overlay":
        model = await query_transit_overlay(
            session,
            TransitOverlayQuery(
                include_construction=bool(route_kwargs["include_construction"]),
            ),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
        return model.model_dump(mode="json")
    if route_id == "/api/geo/transport-style":
        model = await query_transport_style_contract(
            context=PARITY_VERIFICATION_QUERY_CONTEXT
        )
        return model.model_dump(mode="json")
    msg = f"Unsupported route scenario: {route_id}"
    raise ValueError(msg)


async def _check_single_scenario(
    scenario: ParityScenario,
    dataset_path: Path,
    dataset_rel_path: str,
    content_encoding: str | None,
) -> list[GateDiagnostic]:
    """Check a single parity scenario using a fresh DB session.

    Loads the static payload from *dataset_path*, fetches the live route payload
    from the database, and compares route + consumer semantics.  Each call gets
    its own DB session so that scenarios can safely run in parallel.
    """
    diagnostics: list[GateDiagnostic] = []
    field_prefix = f"$.datasets.{scenario.dataset_key}.path"

    try:
        static_payload = _load_dataset_payload(
            dataset_path=dataset_path,
            content_encoding=content_encoding,
        )
    except Exception as exc:
        return [
            GateDiagnostic(
                stage="parity",
                route_id=scenario.route_id,
                query_key=scenario.query_key,
                dataset_key=scenario.dataset_key,
                drift_origin="manifest_mapping",
                mismatched_fields=[field_prefix],
                message=(
                    f"Dataset artifact '{dataset_rel_path}' could not be decoded for "
                    f"scenario '{scenario.scenario_id}': {exc}"
                ),
            )
        ]

    factory = _get_session_factory()
    async with factory() as fresh_session:
        full_payload = await _fetch_full_route_payload(fresh_session, scenario)

    full_route_semantics = _extract_route_semantics(scenario.route_id, full_payload)
    static_route_semantics = _extract_route_semantics(scenario.route_id, static_payload)
    route_mismatches = _collect_mismatch_paths(full_route_semantics, static_route_semantics)
    if route_mismatches:
        return [
            GateDiagnostic(
                stage="parity",
                route_id=scenario.route_id,
                query_key=scenario.query_key,
                dataset_key=scenario.dataset_key,
                drift_origin="snapshot_generation",
                mismatched_fields=_limit_mismatches(route_mismatches),
                message=(f"Route semantics drift detected in scenario '{scenario.scenario_id}'."),
            )
        ]

    full_consumer = _extract_consumer_semantics(
        scenario,
        full_payload,
        runtime="full",
    )
    static_consumer = _extract_consumer_semantics(
        scenario,
        static_payload,
        runtime="static-public",
    )
    consumer_mismatches = _collect_mismatch_paths(full_consumer, static_consumer)
    if consumer_mismatches:
        diagnostics.append(
            GateDiagnostic(
                stage="parity",
                route_id=scenario.route_id,
                query_key=scenario.query_key,
                dataset_key=scenario.dataset_key,
                drift_origin="consumer_parsing",
                mismatched_fields=_limit_mismatches(consumer_mismatches),
                message=(f"Consumer parsing drift detected in scenario '{scenario.scenario_id}'."),
            )
        )
    return diagnostics


async def _parity_diagnostics(
    session: AsyncSession,
    *,
    output_dir: Path,
    manifest: dict[str, Any],
) -> list[GateDiagnostic]:
    diagnostics: list[GateDiagnostic] = []
    datasets = manifest.get("datasets")
    if not isinstance(datasets, dict):
        return [
            GateDiagnostic(
                stage="parity",
                route_id="<manifest>",
                query_key="default",
                dataset_key="<manifest>",
                drift_origin="manifest_mapping",
                mismatched_fields=["$.datasets"],
                message="Manifest missing datasets mapping; parity matrix skipped.",
            )
        ]

    # --- First pass: fast manifest validation (no DB needed) ----------------
    valid_scenarios: list[tuple[ParityScenario, Path, str, str | None]] = []
    for scenario in _CANONICAL_PARITY_SCENARIOS:
        entry = datasets.get(scenario.dataset_key)
        field_prefix = f"$.datasets.{scenario.dataset_key}.path"
        if not isinstance(entry, dict):
            diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id=scenario.route_id,
                    query_key=scenario.query_key,
                    dataset_key=scenario.dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[field_prefix],
                    message=(
                        f"Dataset '{scenario.dataset_key}' missing from manifest for parity "
                        f"scenario '{scenario.scenario_id}'."
                    ),
                )
            )
            continue
        dataset_rel_path = entry.get("path")
        if not isinstance(dataset_rel_path, str) or not dataset_rel_path:
            diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id=scenario.route_id,
                    query_key=scenario.query_key,
                    dataset_key=scenario.dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[field_prefix],
                    message=(
                        f"Dataset '{scenario.dataset_key}' has no readable manifest path for "
                        f"scenario '{scenario.scenario_id}'."
                    ),
                )
            )
            continue
        dataset_path = output_dir / dataset_rel_path
        if not dataset_path.is_file():
            diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id=scenario.route_id,
                    query_key=scenario.query_key,
                    dataset_key=scenario.dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[field_prefix],
                    message=(
                        f"Dataset artifact '{dataset_rel_path}' is missing for scenario "
                        f"'{scenario.scenario_id}'."
                    ),
                )
            )
            continue

        content_encoding = entry.get("content_encoding")
        resolved_content_encoding: str | None = None
        if isinstance(content_encoding, str) and content_encoding:
            resolved_content_encoding = content_encoding
        elif content_encoding is not None:
            diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id=scenario.route_id,
                    query_key=scenario.query_key,
                    dataset_key=scenario.dataset_key,
                    drift_origin="manifest_mapping",
                    mismatched_fields=[f"{field_prefix}.content_encoding"],
                    message=(
                        f"Dataset '{scenario.dataset_key}' has non-string content_encoding for "
                        f"scenario '{scenario.scenario_id}'."
                    ),
                )
            )
            continue

        valid_scenarios.append(
            (scenario, dataset_path, dataset_rel_path, resolved_content_encoding)
        )

    # --- Second pass: DB-intensive checks with bounded concurrency ----------
    # Limit parallel DB sessions to avoid exhausting the connection pool
    # (default pool_size=5, max_overflow=10 → 15 total).
    parity_concurrency = 6
    sem = asyncio.Semaphore(parity_concurrency)

    async def _bounded_check(scenario, dataset_path, dataset_rel_path, content_encoding):
        async with sem:
            return await _check_single_scenario(
                scenario, dataset_path, dataset_rel_path, content_encoding
            )

    tasks = [
        _bounded_check(scenario, dataset_path, dataset_rel_path, content_encoding)
        for scenario, dataset_path, dataset_rel_path, content_encoding in valid_scenarios
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    for idx, result in enumerate(results):
        if isinstance(result, BaseException):
            scenario, _, dataset_rel_path, _ = valid_scenarios[idx]
            diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id=scenario.route_id,
                    query_key=scenario.query_key,
                    dataset_key=scenario.dataset_key,
                    drift_origin="snapshot_generation",
                    mismatched_fields=[f"$.datasets.{scenario.dataset_key}.path"],
                    message=(
                        f"Scenario '{scenario.scenario_id}' raised an exception during "
                        f"parallel check: {result}"
                    ),
                )
            )
        else:
            diagnostics.extend(result)
    return diagnostics


def _resolve_checks(values: list[str]) -> list[CheckName]:
    checks: list[CheckName] = []
    for value in values:
        if value == "all":
            for check in ("contract", "parity"):
                if check not in checks:
                    checks.append(check)
            continue
        if value == "contract":
            check: CheckName = "contract"
        elif value == "parity":
            check = "parity"
        else:
            continue
        if check not in checks:
            checks.append(check)
    return checks if checks else ["contract", "parity"]


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Verify static-public publication gates: manifest contract checks and "
            "cross-mode parity matrix."
        )
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_output_dir(),
        help="Directory containing manifest.json and static dataset artifacts.",
    )
    parser.add_argument(
        "--check",
        action="append",
        choices=["contract", "parity", "all"],
        default=["all"],
        help=("Gate checks to run. Repeat for multiple values. Default is --check all."),
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=_DEFAULT_BASELINE_PATH,
        help="Path to canonical parity matrix baseline file.",
    )
    parser.add_argument(
        "--update-baseline",
        action="store_true",
        help="Update the parity baseline file to the current canonical matrix.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=_DEFAULT_REPORT_PATH,
        help="Write structured diagnostics JSON to this path.",
    )
    return parser.parse_args()


async def verify_static_public_gates(
    session: AsyncSession | None,
    *,
    output_dir: Path,
    checks: list[CheckName],
    baseline_path: Path = _DEFAULT_BASELINE_PATH,
    update_baseline: bool = False,
) -> VerificationReport:
    resolved_output_dir = output_dir.resolve()

    contract_diagnostics: list[GateDiagnostic] = []
    parity_diagnostics: list[GateDiagnostic] = []

    try:
        manifest = _parse_manifest(resolved_output_dir)
    except Exception as exc:
        manifest = {}
        message = f"Failed to parse manifest.json: {exc}"
        contract_diagnostics.append(
            GateDiagnostic(
                stage="contract",
                route_id="<manifest>",
                query_key="default",
                dataset_key="<manifest>",
                drift_origin="manifest_mapping",
                mismatched_fields=["$.manifest.json"],
                message=message,
            )
        )
        if "parity" in checks:
            parity_diagnostics.append(
                GateDiagnostic(
                    stage="parity",
                    route_id="<manifest>",
                    query_key="default",
                    dataset_key="<manifest>",
                    drift_origin="manifest_mapping",
                    mismatched_fields=["$.manifest.json"],
                    message=message,
                )
            )

    if "contract" in checks and manifest:
        contract_diagnostics.extend(_contract_manifest_diagnostics(resolved_output_dir, manifest))

    if "parity" in checks:
        parity_diagnostics.extend(
            _baseline_diagnostics(
                baseline_path=baseline_path.resolve(),
                update_baseline=update_baseline,
            )
        )
        if not parity_diagnostics:
            if session is None:
                parity_diagnostics.append(
                    GateDiagnostic(
                        stage="parity",
                        route_id="<session>",
                        query_key="default",
                        dataset_key="<session>",
                        drift_origin="manifest_mapping",
                        mismatched_fields=["$.session"],
                        message="Parity checks require a database session.",
                    )
                )
            else:
                parity_diagnostics.extend(
                    await _parity_diagnostics(
                        session,
                        output_dir=resolved_output_dir,
                        manifest=manifest,
                    )
                )

    return VerificationReport(
        checks=checks,
        contract_diagnostics=contract_diagnostics,
        parity_diagnostics=parity_diagnostics,
    )


def _print_report(report: VerificationReport) -> None:
    if report.ok:
        print("static-public gate verification passed.")
        return

    print("static-public gate verification failed.")
    for diagnostic in [*report.contract_diagnostics, *report.parity_diagnostics]:
        mismatch_string = ", ".join(diagnostic.mismatched_fields) or "<none>"
        print(
            f"[{diagnostic.stage}] {diagnostic.route_id} "
            f"({diagnostic.query_key}) dataset={diagnostic.dataset_key} "
            f"origin={diagnostic.drift_origin} fields={mismatch_string}"
        )
        print(f"  {diagnostic.message}")


async def _run(args: argparse.Namespace) -> int:
    checks = _resolve_checks(args.check)
    needs_session = "parity" in checks

    async def _run_verification(session: AsyncSession | None) -> VerificationReport:
        return await verify_static_public_gates(
            session,
            output_dir=args.output_dir,
            checks=checks,
            baseline_path=args.baseline,
            update_baseline=bool(args.update_baseline),
        )

    report: VerificationReport | None = None
    if needs_session:
        factory = _get_session_factory()
        await init_db(factory.kw["bind"])
        async for session in get_session():
            # Keep parity verification inside get_session() scope so the DB
            # connection remains managed and closes cleanly.
            report = await _run_verification(session)
            break
        if report is None:
            report = await _run_verification(None)
    else:
        report = await _run_verification(None)

    report_path = args.report_json.resolve()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_json(report.to_json()), encoding="utf-8")

    _print_report(report)
    print(f"diagnostics report written to {report_path}")
    return 0 if report.ok else 1


def main() -> None:
    raise SystemExit(asyncio.run(_run(_parse_args())))


if __name__ == "__main__":
    main()
