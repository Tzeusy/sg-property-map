from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from sqlalchemy import asc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from main.application.queries.configuration import query_accessibility_dimensions
from main.application.queries.geodata import (
    AmenitiesQuery,
    ResidentialBuildingsQuery,
    RoadOverlayQuery,
    TransitOverlayQuery,
    query_amenities,
    query_residential_buildings,
    query_road_overlay,
    query_transit_overlay,
)
from main.application.queries.observability import PUBLIC_EXPORT_QUERY_CONTEXT
from main.application.queries.transactions import (
    TransactionHeatmapQuery,
    query_transaction_heatmap,
    transaction_metric_signal_expr,
)
from main.application.queries.transport_style import query_transport_style_contract
from main.config.logging import get_logger
from main.config.settings import get_settings
from main.heatmap.filter_semantics import classify_property_class
from main.models.heatmap_accessibility import (
    HeatmapAccessibilityRun,
    HeatmapAccessibilityScore,
)
from main.models.property import Property
from main.models.transaction import Transaction
from main.public_export.artifact_paths import resolve_publication_artifact_path
from main.public_export.contracts import (
    ALL_EXPORT_DATASET_KEYS,
    ExportDatasetKey,
    static_export_contract_manifest_metadata,
    validate_static_export_payload_for_contract,
)
from main.services.geodata_health import list_geodata_statuses
from main.services.heatmap_accessibility import precompute_heatmap_accessibility_scores

_logger = get_logger(__name__, component="public_export")

_ALL_DATASET_KEYS: tuple[ExportDatasetKey, ...] = ALL_EXPORT_DATASET_KEYS
_DEFAULT_OUTPUT_DIR = Path("build/static-public-map")
_DEFAULT_RETENTION_LIMIT = 5
_MANIFEST_FILENAME = "manifest.json"
_REVISIONS_DIRNAME = "revisions"
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_UNSUPPORTED_QUERY_VALUE_TOKEN = "__any__"
_ROUTE_SNAPSHOT_VARIANTS: tuple[tuple[str, dict[str, str], ExportDatasetKey], ...] = (
    (
        "/stats/transactions/heatmap",
        {"dataset": "all", "metric": "psf"},
        "heatmap",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "sale", "metric": "psf"},
        "heatmap_sale",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "rental", "metric": "psf"},
        "heatmap_rental",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "sale", "metric": "price"},
        "heatmap_price_sale",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "rental", "metric": "price"},
        "heatmap_price_rental",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "all", "metric": "accessibility"},
        "heatmap_accessibility",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "sale", "metric": "accessibility"},
        "heatmap_accessibility_sale",
    ),
    (
        "/stats/transactions/heatmap",
        {"dataset": "rental", "metric": "accessibility"},
        "heatmap_accessibility_rental",
    ),
    ("/geo/amenities", {}, "amenities"),
    ("/geo/road-overlay", {}, "road_overlay"),
    ("/geo/transit-overlay", {}, "transit_overlay"),
    ("/geo/transport-style", {}, "transport_style"),
)
_EXPLICIT_UNSUPPORTED_ROUTE_VARIANTS: tuple[tuple[str, dict[str, str], list[str], str], ...] = (
    (
        "/stats/transactions/heatmap",
        {"dataset": "all", "metric": "price"},
        ["dataset", "metric"],
        "metric=price requires dataset=sale or dataset=rental",
    ),
)
_HEATMAP_ADVANCED_FILTER_QUERY_KEYS: tuple[str, ...] = (
    "contract_date_from",
    "contract_date_to",
    "price_max",
    "price_min",
    "property_class",
    "room_count",
    "room_count_min",
    "sqft_max",
    "sqft_min",
    "tenure_max",
    "tenure_min",
)
_ROUTE_SNAPSHOT_STATIC_POLICIES: dict[str, dict[str, Any]] = {
    "/geo/amenities": {
        "ignored_query_keys": ["as_of", "bbox", "facility_type", "include_construction"],
        "unsupported_query_keys": [],
        "unsupported_reason": (
            "Static-public amenities snapshots publish the canonical full payload only."
        ),
    },
    "/geo/road-overlay": {
        "ignored_query_keys": ["as_of", "bbox", "include_construction", "road_class"],
        "unsupported_query_keys": [],
        "unsupported_reason": (
            "Static-public road-overlay snapshots publish the canonical full payload only."
        ),
    },
    "/geo/transit-overlay": {
        "ignored_query_keys": ["as_of", "bbox", "include_construction"],
        "unsupported_query_keys": [],
        "unsupported_reason": (
            "Static-public transit-overlay snapshots publish the canonical full payload only."
        ),
    },
    "/geo/transport-style": {
        "ignored_query_keys": [],
        "unsupported_query_keys": [],
        "unsupported_reason": (
            "Static-public transport-style snapshots publish the canonical route payload."
        ),
    },
}
_STATIC_CAPABILITY_SCHEMA_VERSION = 1
_HEATMAP_LAYER_MISSING_REASON = (
    "This static-public revision does not publish a transactions heatmap snapshot."
)
_HEATMAP_ADVANCED_FILTERS_REASON = (
    "This static-public revision does not publish filterable sale and rental heatmap "
    "datasets required for advanced filtering."
)
_GEO_OVERLAYS_MISSING_REASON = (
    "This static-public revision does not publish both amenities and transit-overlay datasets."
)
_LISTING_SURFACE_REASON = (
    "Static-public mode does not expose live listing queries, annotations, or user-scoped "
    "listing workflows."
)
_CANONICAL_PROPERTY_COMPARISON_MISSING_REASON = (
    "This static-public revision does not publish same-revision canonical-property "
    "and transaction-evidence datasets required for comparison."
)
_CANONICAL_PROPERTY_COMPARISON_REQUIRED_DATASETS: tuple[ExportDatasetKey, ...] = (
    "residential_listings",
    "transactions_browsable",
)
_FILTERABLE_HEATMAP_REQUIRED_DATASETS = {
    "heatmap_filterable_sale",
    "heatmap_filterable_rental",
}
_HEATMAP_LAYER_DATASETS = {
    "heatmap",
    "heatmap_sale",
    "heatmap_rental",
    "heatmap_price_sale",
    "heatmap_price_rental",
    "heatmap_accessibility",
    "heatmap_accessibility_sale",
    "heatmap_accessibility_rental",
}
_BOOTSTRAP_SCOPE_DATASETS: tuple[Literal["sale", "rental"], ...] = ("sale", "rental")
_BOOTSTRAP_CHUNK_MAX_BYTES = 10 * 1024 * 1024
_BOOTSTRAP_STARTUP_MAX_BYTES = 25 * 1024 * 1024
_BOOTSTRAP_STARTUP_DATASET_KEYS = (
    "heatmap",
    "heatmap_sale",
    "heatmap_rental",
    "heatmap_bootstrap",
)
_BOOTSTRAP_CHUNK_DIR = "datasets/bootstrap"
_COMPRESSED_EXPORT_DATASET_KEYS: set[ExportDatasetKey] = {
    "accessibility_signals",
    "amenities",
    "heatmap_filterable_sale",
    "heatmap_filterable_rental",
    "residential_listings",
    "transactions_browsable",
}
_GZIP_CONTENT_ENCODING = "gzip"


@dataclass(frozen=True, slots=True)
class PublicExportResult:
    output_dir: Path
    manifest: dict[str, Any]


async def export_static_public_artifacts(
    session: AsyncSession,
    *,
    output_dir: Path,
    dataset_keys: list[str] | None = None,
    as_of: date | None = None,
    retention_limit: int = _DEFAULT_RETENTION_LIMIT,
) -> PublicExportResult:
    if session.bind is None:
        raise ValueError("Public export requires a database-bound session.")
    session_factory = async_sessionmaker(
        bind=session.bind,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    selected = _resolve_dataset_keys(dataset_keys)
    resolved_output_dir = output_dir.resolve()
    _validate_retention_limit(retention_limit)
    resolved_output_dir.parent.mkdir(parents=True, exist_ok=True)
    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    active_manifest_path = resolved_output_dir / _MANIFEST_FILENAME
    current_active_manifest = _load_manifest_file(active_manifest_path)
    current_active_revision = _resolve_active_revision(current_active_manifest)
    current_rollback_revision = _resolve_previous_revision(current_active_manifest)

    staged_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{resolved_output_dir.name}.staging.",
            dir=str(resolved_output_dir.parent),
        )
    )
    staged_promoted = False
    promoted_revision_dir: Path | None = None
    promoted_revision_created = False
    active_manifest_promoted = False
    try:
        datasets = await build_static_public_datasets(
            session_factory=session_factory,
            selected=selected,
            as_of=as_of,
        )
        revision_manifest = _write_export(staged_dir, datasets)
        _validate_manifest_integrity(base_dir=staged_dir, manifest=revision_manifest)
        revision_id = _derive_revision_id(revision_manifest)
        promoted_revision_dir, promoted_revision_created = _promote_staged_revision(
            staged_dir=staged_dir,
            revisions_dir=resolved_output_dir / _REVISIONS_DIRNAME,
            revision_id=revision_id,
        )
        staged_promoted = True

        active_manifest = _build_active_manifest(
            revision_manifest=revision_manifest,
            revision_id=revision_id,
            previous_manifest=current_active_manifest,
        )
        _validate_manifest_integrity(base_dir=resolved_output_dir, manifest=active_manifest)
        _prune_revisions(
            revisions_dir=resolved_output_dir / _REVISIONS_DIRNAME,
            retention_limit=retention_limit,
            protected_revision_ids={
                revision_id,
                current_active_revision,
                current_rollback_revision,
            },
        )
        _atomic_write_text(active_manifest_path, _render_json(active_manifest))
        active_manifest_promoted = True
        return PublicExportResult(output_dir=resolved_output_dir, manifest=active_manifest)
    except Exception:
        if not staged_promoted:
            shutil.rmtree(staged_dir, ignore_errors=True)
        if (
            promoted_revision_created
            and not active_manifest_promoted
            and promoted_revision_dir is not None
            and promoted_revision_dir.exists()
        ):
            shutil.rmtree(promoted_revision_dir, ignore_errors=True)
        raise


def rollback_static_public_artifacts(
    *,
    output_dir: Path,
    target_revision: str | None = None,
    retention_limit: int = _DEFAULT_RETENTION_LIMIT,
) -> PublicExportResult:
    resolved_output_dir = output_dir.resolve()
    _validate_retention_limit(retention_limit)
    active_manifest_path = resolved_output_dir / _MANIFEST_FILENAME
    active_manifest = _load_manifest_file(active_manifest_path)
    if active_manifest is None:
        msg = f"No active manifest found at {active_manifest_path}"
        raise ValueError(msg)

    current_active_revision = _resolve_active_revision(active_manifest)
    current_rollback_revision = _resolve_previous_revision(active_manifest)
    if current_active_revision is None:
        msg = "Cannot rollback because the active revision is not recorded."
        raise ValueError(msg)

    requested_revision = target_revision or _resolve_previous_revision(active_manifest)
    if requested_revision is None:
        msg = "No rollback target revision is available."
        raise ValueError(msg)

    revision_dir = resolved_output_dir / _REVISIONS_DIRNAME / requested_revision
    if not revision_dir.is_dir():
        msg = f"Rollback target revision does not exist: {requested_revision}"
        raise ValueError(msg)

    revision_manifest_path = revision_dir / _MANIFEST_FILENAME
    revision_manifest = _load_manifest_file(revision_manifest_path)
    if revision_manifest is None:
        msg = f"Missing revision manifest for rollback target: {requested_revision}"
        raise ValueError(msg)

    _validate_manifest_integrity(base_dir=revision_dir, manifest=revision_manifest)
    rolled_back_manifest = _build_active_manifest(
        revision_manifest=revision_manifest,
        revision_id=requested_revision,
        previous_manifest=active_manifest,
    )
    _validate_manifest_integrity(base_dir=resolved_output_dir, manifest=rolled_back_manifest)
    _prune_revisions(
        revisions_dir=resolved_output_dir / _REVISIONS_DIRNAME,
        retention_limit=retention_limit,
        protected_revision_ids={
            requested_revision,
            current_active_revision,
            current_rollback_revision,
        },
    )
    _atomic_write_text(active_manifest_path, _render_json(rolled_back_manifest))
    return PublicExportResult(output_dir=resolved_output_dir, manifest=rolled_back_manifest)


def _resolve_dataset_keys(dataset_keys: list[str] | None) -> tuple[ExportDatasetKey, ...]:
    if not dataset_keys or "all" in dataset_keys:
        return _ALL_DATASET_KEYS

    unknown = sorted(set(dataset_keys) - set(_ALL_DATASET_KEYS))
    if unknown:
        msg = f"Unknown dataset key(s): {', '.join(unknown)}"
        raise ValueError(msg)
    return tuple(key for key in _ALL_DATASET_KEYS if key in set(dataset_keys))


async def _build_one_with_session(
    factory: async_sessionmaker[AsyncSession],
    key: ExportDatasetKey,
    builder,
    **kwargs: Any,
) -> tuple[ExportDatasetKey, tuple[str, dict[str, Any], dict[str, Any]]]:
    """Run a single dataset builder with its own DB session."""
    async with factory() as sess:
        result = await builder(session=sess, **kwargs)
    return key, result


async def _build_amenities_dataset(
    *,
    session: AsyncSession,
    as_of: date | None,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    amenities = await query_amenities(
        session,
        AmenitiesQuery(as_of=as_of),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    amenities_payload = amenities.model_dump(mode="json")
    return (
        "datasets/geodata/amenities.json.gz",
        amenities_payload,
        {
            "git_commit": git_revision,
            "as_of": amenities_payload["as_of"],
            "record_count": amenities_payload["total"],
        },
    )


async def _build_residential_listings_dataset(
    *,
    session: AsyncSession,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    residential = await query_residential_buildings(
        session,
        ResidentialBuildingsQuery(),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    residential_payload = residential.model_dump(mode="json", exclude={"bbox"})
    latest_property_updated_at = await session.scalar(
        select(func.max(Property.updated_at)).where(
            Property.lat.is_not(None),
            Property.lon.is_not(None),
        )
    )
    return (
        "datasets/geodata/residential-listings.json.gz",
        residential_payload,
        {
            "git_commit": git_revision,
            "record_count": residential.total,
            "as_of": (
                latest_property_updated_at.date().isoformat()
                if latest_property_updated_at is not None
                else None
            ),
            "max_updated_at": (
                latest_property_updated_at.isoformat()
                if latest_property_updated_at is not None
                else None
            ),
        },
    )


async def _build_transit_overlay_dataset(
    *,
    session: AsyncSession,
    as_of: date | None,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    transit = await query_transit_overlay(
        session,
        TransitOverlayQuery(as_of=as_of),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    transit_payload = transit.model_dump(mode="json")
    return (
        "datasets/geodata/transit-overlay.json",
        transit_payload,
        {
            "git_commit": git_revision,
            "as_of": transit_payload["as_of"],
            "line_count": transit_payload["total_lines"],
            "station_count": transit_payload["total_stations"],
        },
    )


async def _build_road_overlay_dataset(
    *,
    session: AsyncSession,
    as_of: date | None,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    road_overlay = await query_road_overlay(
        session,
        RoadOverlayQuery(as_of=as_of),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    road_overlay_payload = road_overlay.model_dump(mode="json")
    return (
        "datasets/geodata/road-overlay.json",
        road_overlay_payload,
        {
            "git_commit": git_revision,
            "as_of": road_overlay_payload["as_of"],
            "line_count": road_overlay_payload["total_lines"],
            "segment_count": road_overlay_payload["total_segments"],
        },
    )


async def _build_transport_style_dataset(
    *,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    transport_style = await query_transport_style_contract(
        context=PUBLIC_EXPORT_QUERY_CONTEXT
    )
    transport_style_payload = transport_style.model_dump(mode="json")
    return (
        "datasets/geodata/transport-style.json",
        transport_style_payload,
        {
            "git_commit": git_revision,
            "contract_version": transport_style_payload["contract_version"],
            "line_count": len(transport_style_payload["train_lines"]),
        },
    )


async def _build_geodata_freshness_dataset(
    *,
    session: AsyncSession,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    statuses = await list_geodata_statuses(session)
    freshness_items = [
        {
            "family": status.family,
            "cadence_bucket": status.cadence_bucket,
            "source_name": status.source_name,
            "fetched_at": status.fetched_at.isoformat() if status.fetched_at else None,
            "published_at": (status.published_at.isoformat() if status.published_at else None),
            "freshness_state": status.freshness_state,
            "active_alerts": list(status.active_alerts),
            "last_error": status.last_error,
        }
        for status in statuses
    ]
    latest_published_at = max(
        (item["published_at"] for item in freshness_items if item["published_at"] is not None),
        default=None,
    )
    stale_family_count = sum(1 for item in freshness_items if item["freshness_state"] != "fresh")
    freshness_payload = {
        "items": freshness_items,
        "total": len(freshness_items),
    }
    return (
        "datasets/geodata/freshness.json",
        freshness_payload,
        {
            "git_commit": git_revision,
            "family_count": len(freshness_items),
            "latest_published_at": latest_published_at,
            "stale_family_count": stale_family_count,
        },
    )


async def build_static_public_datasets(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    selected: tuple[ExportDatasetKey, ...],
    as_of: date | None,
) -> dict[ExportDatasetKey, tuple[str, dict[str, Any], dict[str, Any]]]:
    """Build datasets without storage mutation using explicit isolated DB sessions.

    The caller owns the factory. This function opens one session per independent
    builder so the existing parallel-query behavior remains explicit. The
    accessibility precompute is the only write phase and commits before dependent
    dataset reads begin.
    """
    datasets: dict[ExportDatasetKey, tuple[str, dict[str, Any], dict[str, Any]]] = {}
    git_revision = _resolve_git_revision()
    selected_set: set[ExportDatasetKey] = set(selected)
    factory = session_factory

    # --- Phase 0: accessibility precompute (must commit before parallel builds) ---

    accessibility_keys: set[ExportDatasetKey] = {
        "accessibility_signals",
        "heatmap_accessibility",
        "heatmap_accessibility_sale",
        "heatmap_accessibility_rental",
    }
    if accessibility_keys & selected_set:
        async with factory() as precompute_session:
            settings = get_settings()
            result = await precompute_heatmap_accessibility_scores(
                precompute_session,
                scoring_config=settings.scoring_config,
            )
            await precompute_session.commit()
        _logger.info(
            "accessibility_precompute_ensured",
            run_id=result.run_id,
            score_count=result.score_count,
            reused=result.reused_existing_run,
        )

    # --- Phase 1: gather all independent dataset tasks ---

    _dataset_result = tuple[ExportDatasetKey, tuple[str, dict[str, Any], dict[str, Any]]]
    tasks: list[tuple[ExportDatasetKey, Any]] = []

    # Heatmap variants (each gets its own session via _build_one_with_session)
    heatmap_variants: tuple[tuple[ExportDatasetKey, str, str, str], ...] = (
        ("heatmap", "all", "psf", "datasets/transactions-heatmap.json"),
        ("heatmap_sale", "sale", "psf", "datasets/transactions-heatmap-sale.json"),
        ("heatmap_rental", "rental", "psf", "datasets/transactions-heatmap-rental.json"),
        (
            "heatmap_price_sale",
            "sale",
            "price",
            "datasets/transactions-heatmap-price-sale.json",
        ),
        (
            "heatmap_price_rental",
            "rental",
            "price",
            "datasets/transactions-heatmap-price-rental.json",
        ),
        (
            "heatmap_accessibility",
            "all",
            "accessibility",
            "datasets/transactions-heatmap-accessibility.json",
        ),
        (
            "heatmap_accessibility_sale",
            "sale",
            "accessibility",
            "datasets/transactions-heatmap-accessibility-sale.json",
        ),
        (
            "heatmap_accessibility_rental",
            "rental",
            "accessibility",
            "datasets/transactions-heatmap-accessibility-rental.json",
        ),
    )
    for key, ds, metric, path in heatmap_variants:
        if key in selected_set:
            tasks.append(
                (
                    key,
                    _build_one_with_session(
                        factory,
                        key,
                        _build_heatmap_dataset,
                        dataset=ds,
                        metric=metric,
                        relative_path=path,
                        git_revision=git_revision,
                    ),
                )
            )

    # Filterable heatmaps (independent of each other, but bootstrap depends on them)
    if "heatmap_filterable_sale" in selected_set:
        tasks.append(
            (
                "heatmap_filterable_sale",
                _build_one_with_session(
                    factory,
                    "heatmap_filterable_sale",
                    _build_filterable_heatmap_dataset,
                    dataset="sale",
                    relative_path="datasets/transactions-heatmap-filterable-sale.json.gz",
                    git_revision=git_revision,
                ),
            )
        )
    if "heatmap_filterable_rental" in selected_set:
        tasks.append(
            (
                "heatmap_filterable_rental",
                _build_one_with_session(
                    factory,
                    "heatmap_filterable_rental",
                    _build_filterable_heatmap_dataset,
                    dataset="rental",
                    relative_path="datasets/transactions-heatmap-filterable-rental.json.gz",
                    git_revision=git_revision,
                ),
            )
        )

    # Accessibility signals
    if "accessibility_signals" in selected_set:
        tasks.append(
            (
                "accessibility_signals",
                _build_one_with_session(
                    factory,
                    "accessibility_signals",
                    _build_accessibility_signals_dataset,
                    relative_path="datasets/accessibility-signals.json.gz",
                    git_revision=git_revision,
                ),
            )
        )

    # Amenities (needs session + as_of)
    if "amenities" in selected_set:
        tasks.append(
            (
                "amenities",
                _build_one_with_session(
                    factory,
                    "amenities",
                    _build_amenities_dataset,
                    as_of=as_of,
                    git_revision=git_revision,
                ),
            )
        )

    # Residential listings (needs session)
    if "residential_listings" in selected_set:
        tasks.append(
            (
                "residential_listings",
                _build_one_with_session(
                    factory,
                    "residential_listings",
                    _build_residential_listings_dataset,
                    git_revision=git_revision,
                ),
            )
        )

    # Road overlay (needs session + as_of)
    if "road_overlay" in selected_set:
        tasks.append(
            (
                "road_overlay",
                _build_one_with_session(
                    factory,
                    "road_overlay",
                    _build_road_overlay_dataset,
                    as_of=as_of,
                    git_revision=git_revision,
                ),
            )
        )

    # Transit overlay (needs session + as_of)
    if "transit_overlay" in selected_set:
        tasks.append(
            (
                "transit_overlay",
                _build_one_with_session(
                    factory,
                    "transit_overlay",
                    _build_transit_overlay_dataset,
                    as_of=as_of,
                    git_revision=git_revision,
                ),
            )
        )

    # Transport style (no session needed, but use uniform task pattern)
    if "transport_style" in selected_set:

        async def _transport_style_task() -> _dataset_result:
            return (
                "transport_style",
                await _build_transport_style_dataset(git_revision=git_revision),
            )

        tasks.append(("transport_style", _transport_style_task()))

    # Geodata freshness (needs session)
    if "geodata_freshness" in selected_set:
        tasks.append(
            (
                "geodata_freshness",
                _build_one_with_session(
                    factory,
                    "geodata_freshness",
                    _build_geodata_freshness_dataset,
                    git_revision=git_revision,
                ),
            )
        )

    # Transactions browsable (needs session, all housing segments)
    if "transactions_browsable" in selected_set:
        tasks.append(
            (
                "transactions_browsable",
                _build_one_with_session(
                    factory,
                    "transactions_browsable",
                    _build_transactions_browsable_dataset,
                    relative_path="datasets/transactions-browsable.json.gz",
                    git_revision=git_revision,
                ),
            )
        )

    # --- Run all Phase 1 tasks concurrently ---
    if tasks:
        phase1_results: list[_dataset_result] = await asyncio.gather(
            *[coro for _key, coro in tasks],
        )
        for key, result_tuple in phase1_results:
            datasets[key] = result_tuple

    # --- Phase 2: heatmap_bootstrap (depends on filterable payloads from Phase 1) ---
    if "heatmap_bootstrap" in selected_set:
        filterable_payload_by_scope: dict[Literal["sale", "rental"], dict[str, Any]] = {}
        if "heatmap_filterable_sale" in datasets:
            filterable_payload_by_scope["sale"] = datasets["heatmap_filterable_sale"][1]
        if "heatmap_filterable_rental" in datasets:
            filterable_payload_by_scope["rental"] = datasets["heatmap_filterable_rental"][1]
        async with factory() as bootstrap_session:
            datasets["heatmap_bootstrap"] = await _build_heatmap_bootstrap_dataset(
                session=bootstrap_session,
                relative_path="datasets/transactions-heatmap-bootstrap-index.json",
                git_revision=git_revision,
                filterable_payload_by_scope=filterable_payload_by_scope,
            )

    return datasets


def _heatmap_dataset_clause(dataset: Literal["all", "sale", "rental"]):
    if dataset == "sale":
        return Transaction.price_sgd.is_not(None)
    if dataset == "rental":
        return Transaction.rent_sgd.is_not(None)
    return or_(Transaction.price_sgd.is_not(None), Transaction.rent_sgd.is_not(None))


def _heatmap_metric_signal_clause(
    *,
    dataset: Literal["all", "sale", "rental"],
    metric: Literal["psf", "price", "accessibility"],
):
    if metric == "psf":
        return Transaction.psf.is_not(None)
    if metric == "price":
        if dataset == "sale":
            return Transaction.price_sgd.is_not(None)
        if dataset == "rental":
            return Transaction.rent_sgd.is_not(None)
        msg = "metric=price requires dataset=sale or dataset=rental"
        raise ValueError(msg)
    return None


async def _build_heatmap_dataset(
    *,
    session: AsyncSession,
    dataset: Literal["all", "sale", "rental"],
    metric: Literal["psf", "price", "accessibility"],
    relative_path: str,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    heatmap = await query_transaction_heatmap(
        session,
        get_settings(),
        TransactionHeatmapQuery(dataset=dataset, metric=metric),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    heatmap_payload = heatmap.model_dump(mode="json")
    record_count = int(heatmap_payload["diagnostics"]["filtered_transactions_with_psf"])
    where_clauses = [
        Transaction.project.is_not(None),
        Transaction.project != "",
        Transaction.property_id.is_not(None),
        Property.lat.is_not(None),
        Property.lon.is_not(None),
        _heatmap_dataset_clause(dataset),
    ]
    metric_signal_clause = _heatmap_metric_signal_clause(dataset=dataset, metric=metric)

    if metric == "accessibility":
        latest_accessibility_run_id = await session.scalar(
            select(HeatmapAccessibilityRun.id).order_by(HeatmapAccessibilityRun.id.desc()).limit(1)
        )
        if latest_accessibility_run_id is None:
            last_fetched_at = None
        else:
            last_fetched_at = await session.scalar(
                select(func.max(Transaction.fetched_at))
                .select_from(Transaction)
                .join(Property, Property.id == Transaction.property_id)
                .join(
                    HeatmapAccessibilityScore,
                    (HeatmapAccessibilityScore.property_id == Transaction.property_id)
                    & (HeatmapAccessibilityScore.run_id == latest_accessibility_run_id),
                )
                .where(*where_clauses)
            )
    else:
        assert metric_signal_clause is not None
        last_fetched_at = await session.scalar(
            select(func.max(Transaction.fetched_at))
            .select_from(Transaction)
            .join(Property, Property.id == Transaction.property_id)
            .where(*where_clauses, metric_signal_clause)
        )
    return (
        relative_path,
        heatmap_payload,
        {
            "git_commit": git_revision,
            "dataset": dataset,
            "metric": metric,
            "record_count": record_count,
            "as_of": last_fetched_at.date().isoformat() if last_fetched_at else None,
            "max_fetched_at": last_fetched_at.isoformat() if last_fetched_at else None,
            "zoom": heatmap_payload["zoom"],
            "max_points": heatmap_payload["max_points"],
        },
    )


async def _build_accessibility_signals_dataset(
    *,
    session: AsyncSession,
    relative_path: str,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Build per-property family-signal payloads for client-side accessibility scoring."""
    from main.services.heatmap_accessibility import load_latest_accessibility_scores

    run, scores = await load_latest_accessibility_scores(session)
    if run is None:
        return (
            relative_path,
            {"items": [], "total": 0, "dimensions": []},
            {"git_commit": git_revision, "record_count": 0, "as_of": None},
        )

    # Build a property_id → canonical_name lookup.
    property_ids = [s.property_id for s in scores]
    if property_ids:
        property_rows = (
            await session.execute(
                select(Property.id, Property.canonical_name).where(Property.id.in_(property_ids))
            )
        ).all()
        property_names = {int(row.id): str(row.canonical_name) for row in property_rows}
    else:
        property_names = {}

    # Collect all dimension codes across all score rows.
    all_dimensions: set[str] = set()
    items: list[dict[str, Any]] = []
    for score in scores:
        if not score.family_signals:
            continue
        signals: dict[str, float] = dict(score.family_signals)

        all_dimensions.update(signals.keys())
        project_name = property_names.get(score.property_id, f"property_{score.property_id}")
        items.append(
            {
                "project": project_name,
                "project_key": re.sub(r"[^a-z0-9]+", "", project_name.strip().lower()),
                "lat": float(score.lat),
                "lon": float(score.lon),
                "signals": signals,
            }
        )

    sorted_dimensions = sorted(all_dimensions)

    # Fetch full dimension metadata so static-public does not need the live API.
    dimension_schemas = await query_accessibility_dimensions(
        session,
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    dimension_metadata = [d.model_dump(mode="json", exclude_none=True) for d in dimension_schemas]

    payload = {
        "items": items,
        "total": len(items),
        "dimensions": sorted_dimensions,
        "dimension_metadata": dimension_metadata,
    }
    return (
        relative_path,
        payload,
        {
            "git_commit": git_revision,
            "record_count": len(items),
            "run_id": run.id,
            "as_of": run.as_of.isoformat() if run.as_of else None,
            "dimension_count": len(sorted_dimensions),
        },
    )


def _canonical_project_key_value(project: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", project.strip().lower())


async def _build_filterable_heatmap_dataset(
    *,
    session: AsyncSession,
    dataset: Literal["sale", "rental"],
    relative_path: str,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    display_project_expr = func.coalesce(
        func.nullif(func.trim(Property.canonical_name), ""),
        Transaction.project,
    )
    psf_signal_expr = transaction_metric_signal_expr(metric="psf", dataset=dataset)
    where_clauses = (
        Transaction.project.is_not(None),
        Transaction.project != "",
        Transaction.psf.is_not(None),
        psf_signal_expr.is_not(None),
        Transaction.property_id.is_not(None),
        Property.lat.is_not(None),
        Property.lon.is_not(None),
        _heatmap_dataset_clause(dataset),
    )
    rows = (
        await session.execute(
            select(
                Transaction.id.label("transaction_id"),
                display_project_expr.label("project"),
                Transaction.contract_date.label("contract_date"),
                Transaction.property_type.label("property_type"),
                Transaction.housing_segment.label("housing_segment"),
                Transaction.size_sqft.label("size_sqft"),
                psf_signal_expr.label("psf_signal"),
                Transaction.price_sgd.label("price_sgd"),
                Transaction.rent_sgd.label("rent_sgd"),
                Transaction.lease_total_years.label("lease_total_years"),
                Property.lat.label("lat"),
                Property.lon.label("lon"),
            )
            .select_from(Transaction)
            .join(Property, Property.id == Transaction.property_id)
            .where(*where_clauses)
            .order_by(
                Transaction.contract_date.asc().nulls_last(),
                asc(display_project_expr),
                asc(Transaction.id),
            )
        )
    ).all()

    items: list[dict[str, Any]] = []
    for row in rows:
        project = str(row.project).strip()
        property_type = str(row.property_type)
        contract_date = row.contract_date
        items.append(
            {
                "transaction_id": int(row.transaction_id),
                "project": project,
                "project_key": _canonical_project_key_value(project),
                "contract_date": contract_date.date().isoformat()
                if contract_date is not None
                else None,
                "property_class": classify_property_class(property_type, row.housing_segment),
                "room_count_source_text": property_type,
                "size_sqft": row.size_sqft,
                "dataset_scope": dataset,
                "lat": float(row.lat),
                "lon": float(row.lon),
                "psf_signal": float(row.psf_signal),
                "price_sgd": row.price_sgd,
                "rent_sgd": row.rent_sgd,
                "lease_total_years": row.lease_total_years,
            }
        )

    max_fetched_at = await session.scalar(
        select(func.max(Transaction.fetched_at))
        .select_from(Transaction)
        .join(
            Property,
            Property.id == Transaction.property_id,
        )
        .where(*where_clauses)
    )
    payload = {
        "items": items,
        "total": len(items),
    }
    return (
        relative_path,
        payload,
        {
            "git_commit": git_revision,
            "dataset": dataset,
            "record_count": len(items),
            "as_of": max_fetched_at.date().isoformat() if max_fetched_at else None,
            "max_fetched_at": max_fetched_at.isoformat() if max_fetched_at else None,
        },
    )


async def _build_transactions_browsable_dataset(
    *,
    session: AsyncSession,
    relative_path: str,
    git_revision: str | None,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Build the browsable transactions dataset (all housing segments, with lat/lon)."""
    rows = (
        await session.execute(
            select(
                Transaction.id.label("transaction_id"),
                Transaction.project.label("project"),
                Transaction.address.label("address"),
                Transaction.size_sqft.label("size_sqft"),
                Transaction.property_type.label("property_type"),
                Transaction.price_sgd.label("price_sgd"),
                Transaction.rent_sgd.label("rent_sgd"),
                Transaction.psf.label("psf"),
                Transaction.contract_date.label("contract_date"),
                Transaction.tenure.label("tenure"),
                Transaction.floor_level.label("floor_level"),
                Transaction.hdb_flat_type.label("hdb_flat_type"),
                Transaction.district.label("district"),
                Transaction.property_id.label("property_id"),
                Transaction.housing_segment.label("housing_segment"),
                Transaction.source.label("source"),
                Property.lat.label("lat"),
                Property.lon.label("lon"),
            )
            .select_from(Transaction)
            .outerjoin(Property, Property.id == Transaction.property_id)
            .order_by(
                Transaction.contract_date.asc().nulls_last(),
                asc(Transaction.project),
                asc(Transaction.id),
            )
        )
    ).all()

    items: list[dict[str, Any]] = []
    for row in rows:
        contract_date = row.contract_date
        items.append(
            {
                "transaction_id": int(row.transaction_id),
                "project": str(row.project),
                "address": row.address,
                "size_sqft": row.size_sqft,
                "property_type": str(row.property_type),
                "price_sgd": row.price_sgd,
                "rent_sgd": row.rent_sgd,
                "psf": row.psf,
                "contract_date": contract_date.date().isoformat()
                if contract_date is not None
                else None,
                "tenure": row.tenure,
                "floor_level": row.floor_level,
                "hdb_flat_type": row.hdb_flat_type,
                "district": row.district,
                "property_id": row.property_id,
                "lat": float(row.lat) if row.lat is not None else None,
                "lon": float(row.lon) if row.lon is not None else None,
                "housing_segment": row.housing_segment,
                "source": str(row.source),
            }
        )

    max_fetched_at = await session.scalar(
        select(func.max(Transaction.fetched_at)).select_from(Transaction)
    )
    payload = {
        "items": items,
        "total": len(items),
    }
    return (
        relative_path,
        payload,
        {
            "git_commit": git_revision,
            "record_count": len(items),
            "as_of": max_fetched_at.date().isoformat() if max_fetched_at else None,
            "max_fetched_at": max_fetched_at.isoformat() if max_fetched_at else None,
        },
    )


def _bootstrap_contract_month(contract_date: str | None) -> str:
    if contract_date is None:
        return "unknown"
    return contract_date[:7]


def _build_heatmap_bootstrap_chunk_relative_path(
    *,
    dataset_scope: Literal["sale", "rental"],
    contract_month: str,
    compressed: bool,
) -> str:
    month_key = contract_month.replace("-", "_")
    base_name = f"heatmap-filterable-{dataset_scope}-contract-month-{month_key}.json"
    if compressed:
        base_name += ".gz"
    return f"{_BOOTSTRAP_CHUNK_DIR}/{base_name}"


def _bootstrap_artifact_digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


async def _build_dataset_scope_scale(
    *,
    session: AsyncSession,
    dataset_scope: Literal["sale", "rental"],
) -> dict[str, float | int] | None:
    heatmap = await query_transaction_heatmap(
        session,
        get_settings(),
        TransactionHeatmapQuery(dataset=dataset_scope),
        context=PUBLIC_EXPORT_QUERY_CONTEXT,
    )
    heatmap_payload = heatmap.model_dump(mode="json")
    scale = heatmap_payload.get("scale")
    if not isinstance(scale, dict):
        return None
    return scale


async def _build_heatmap_bootstrap_dataset(
    *,
    session: AsyncSession,
    relative_path: str,
    git_revision: str | None,
    filterable_payload_by_scope: dict[Literal["sale", "rental"], dict[str, Any]],
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    chunk_entries: list[dict[str, Any]] = []
    scopes_payload: dict[str, Any] = {}
    internal_chunk_artifacts: list[dict[str, Any]] = []

    for dataset_scope in _BOOTSTRAP_SCOPE_DATASETS:
        scope_payload = filterable_payload_by_scope.get(dataset_scope)
        if scope_payload is None:
            _, scope_payload, _ = await _build_filterable_heatmap_dataset(
                session=session,
                dataset=dataset_scope,
                relative_path=(f"datasets/transactions-heatmap-filterable-{dataset_scope}.json.gz"),
                git_revision=git_revision,
            )

        scope_items_raw = scope_payload.get("items")
        scope_items = list(scope_items_raw) if isinstance(scope_items_raw, list) else []
        chunk_items_by_key: dict[str, list[dict[str, Any]]] = {}
        for item in scope_items:
            if not isinstance(item, dict):
                continue
            contract_month = _bootstrap_contract_month(item.get("contract_date"))
            chunk_key = f"{dataset_scope}:{contract_month}"
            chunk_items_by_key.setdefault(chunk_key, []).append(item)

        chunk_keys: list[str] = []
        for chunk_key in sorted(chunk_items_by_key):
            contract_month = chunk_key.split(":", 1)[1]
            chunk_items = chunk_items_by_key[chunk_key]
            chunk_payload = {"items": chunk_items, "total": len(chunk_items)}
            rendered_chunk_payload = _render_json(chunk_payload).encode("utf-8")
            if len(rendered_chunk_payload) > _BOOTSTRAP_CHUNK_MAX_BYTES:
                msg = (
                    "Bootstrap chunk size budget exceeded: "
                    f"{chunk_key} bytes={len(rendered_chunk_payload)} "
                    f"max={_BOOTSTRAP_CHUNK_MAX_BYTES}"
                )
                raise ValueError(msg)

            compressed_chunk_payload = gzip.compress(
                rendered_chunk_payload, compresslevel=9, mtime=0
            )
            gzip_path = _build_heatmap_bootstrap_chunk_relative_path(
                dataset_scope=dataset_scope,
                contract_month=contract_month,
                compressed=True,
            )
            gzip_digest = _bootstrap_artifact_digest(compressed_chunk_payload)

            chunk_entries.append(
                {
                    "chunk_key": chunk_key,
                    "dataset_scope": dataset_scope,
                    "partition": {"contract_month": contract_month},
                    "record_count": len(chunk_items),
                    "artifacts": {
                        "gzip": {
                            "path": gzip_path,
                            "bytes": len(compressed_chunk_payload),
                            "sha256": gzip_digest,
                            "content_encoding": _GZIP_CONTENT_ENCODING,
                        },
                    },
                }
            )
            internal_chunk_artifacts.append(
                {
                    "chunk_key": chunk_key,
                    "gzip_path": gzip_path,
                    "gzip_payload": compressed_chunk_payload,
                    "gzip_sha256": gzip_digest,
                }
            )
            chunk_keys.append(chunk_key)

        scopes_payload[dataset_scope] = {
            "dataset_scope": dataset_scope,
            "record_count": len(scope_items),
            "chunk_keys": chunk_keys,
            "scale": await _build_dataset_scope_scale(
                session=session,
                dataset_scope=dataset_scope,
            ),
        }

    payload = {
        "version": 1,
        "chunks": chunk_entries,
        "scopes": scopes_payload,
        "budgets": {
            "max_chunk_bytes": _BOOTSTRAP_CHUNK_MAX_BYTES,
            "max_startup_bytes": _BOOTSTRAP_STARTUP_MAX_BYTES,
        },
    }
    return (
        relative_path,
        payload,
        {
            "git_commit": git_revision,
            "chunk_count": len(chunk_entries),
            "scope_count": len(scopes_payload),
            "record_count": sum(scope["record_count"] for scope in scopes_payload.values()),
            "_internal_chunk_artifacts": internal_chunk_artifacts,
        },
    )


def _encode_dataset_artifact(
    *,
    dataset_key: ExportDatasetKey,
    rendered_payload: bytes,
) -> tuple[bytes, str | None]:
    if dataset_key in _COMPRESSED_EXPORT_DATASET_KEYS:
        return (
            gzip.compress(rendered_payload, compresslevel=9, mtime=0),
            _GZIP_CONTENT_ENCODING,
        )
    return rendered_payload, None


def _write_export(
    staged_dir: Path,
    datasets: dict[ExportDatasetKey, tuple[str, dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    manifest_datasets: dict[str, dict[str, Any]] = {}

    for dataset_key, (relative_path, payload, revision) in datasets.items():
        target_path = staged_dir / relative_path
        target_path.parent.mkdir(parents=True, exist_ok=True)
        revision_metadata = dict(revision)
        revision_internal = {
            key: value for key, value in revision_metadata.items() if key.startswith("_internal_")
        }
        revision_metadata = {
            key: value
            for key, value in revision_metadata.items()
            if not key.startswith("_internal_")
        }
        contract_metadata = static_export_contract_manifest_metadata(dataset_key)
        contract_id = contract_metadata["contract_id"]
        contract_version = contract_metadata["contract_version"]
        validated_payload = validate_static_export_payload_for_contract(
            contract_id=contract_id,
            contract_version=contract_version,
            payload=payload,
        )
        rendered_payload = _render_json(validated_payload).encode("utf-8")
        encoded_payload, content_encoding = _encode_dataset_artifact(
            dataset_key=dataset_key,
            rendered_payload=rendered_payload,
        )
        target_path.write_bytes(encoded_payload)
        digest = hashlib.sha256(encoded_payload).hexdigest()

        entry: dict[str, Any] = {
            "path": relative_path,
            "sha256": digest,
            "bytes": len(encoded_payload),
            "contract_id": contract_id,
            "contract_version": contract_version,
            "contract": {
                "id": contract_metadata["id"],
                "version": contract_metadata["version"],
            },
            "revision": revision_metadata,
        }
        if content_encoding is not None:
            entry["content_encoding"] = content_encoding
        if dataset_key == "geodata_freshness":
            entry["freshness"] = {
                "families": revision["family_count"],
                "stale_families": revision["stale_family_count"],
                "latest_published_at": revision["latest_published_at"],
            }
        manifest_datasets[dataset_key] = entry

        if dataset_key == "heatmap_bootstrap":
            _write_bootstrap_chunk_artifacts(
                staged_dir=staged_dir,
                payload=validated_payload,
                internal_metadata=revision_internal,
            )

    _enforce_bootstrap_startup_budget(manifest_datasets)

    manifest_dataset_keys = set(manifest_datasets.keys())
    manifest_capabilities = _build_manifest_capabilities(manifest_dataset_keys)
    heatmap_advanced_filters_supported = (
        manifest_capabilities["features"]["heatmap_advanced_filters"]["state"] == "supported"
    )
    manifest = {
        "version": 1,
        "datasets": manifest_datasets,
        "route_snapshots": _build_route_snapshot_manifest(
            manifest_datasets,
            heatmap_advanced_filters_supported=heatmap_advanced_filters_supported,
        ),
        "capabilities": manifest_capabilities,
    }
    (staged_dir / _MANIFEST_FILENAME).write_text(_render_json(manifest), encoding="utf-8")
    return manifest


def _write_bootstrap_chunk_artifacts(
    *,
    staged_dir: Path,
    payload: dict[str, Any],
    internal_metadata: dict[str, Any],
) -> None:
    artifacts_raw = internal_metadata.get("_internal_chunk_artifacts")
    if not isinstance(artifacts_raw, list):
        msg = "Bootstrap dataset is missing internal chunk artifacts for export writing."
        raise ValueError(msg)

    chunk_metadata_by_key: dict[str, dict[str, Any]] = {}
    chunks = payload.get("chunks")
    if isinstance(chunks, list):
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            chunk_key = chunk.get("chunk_key")
            if not isinstance(chunk_key, str) or not chunk_key:
                continue
            chunk_metadata_by_key[chunk_key] = chunk

    for artifact in artifacts_raw:
        if not isinstance(artifact, dict):
            continue
        chunk_key = artifact.get("chunk_key")
        if not isinstance(chunk_key, str) or not chunk_key:
            continue

        chunk_metadata = chunk_metadata_by_key.get(chunk_key)
        if chunk_metadata is None:
            msg = f"Bootstrap chunk metadata missing for key {chunk_key!r}."
            raise ValueError(msg)
        artifact_metadata = chunk_metadata.get("artifacts")
        if not isinstance(artifact_metadata, dict):
            msg = f"Bootstrap chunk artifacts metadata missing for key {chunk_key!r}."
            raise ValueError(msg)

        gzip_path = artifact.get("gzip_path")
        gzip_payload = artifact.get("gzip_payload")
        if not isinstance(gzip_path, str) or not isinstance(gzip_payload, bytes):
            msg = f"Bootstrap chunk gzip payload missing for key {chunk_key!r}."
            raise ValueError(msg)
        gzip_target = staged_dir / gzip_path
        gzip_target.parent.mkdir(parents=True, exist_ok=True)
        gzip_target.write_bytes(gzip_payload)

        gzip_entry = artifact_metadata.get("gzip")
        if not isinstance(gzip_entry, dict):
            msg = f"Bootstrap chunk gzip metadata missing for key {chunk_key!r}."
            raise ValueError(msg)
        if gzip_entry.get("sha256") != _bootstrap_artifact_digest(gzip_payload):
            msg = f"Bootstrap chunk gzip digest mismatch for key {chunk_key!r}."
            raise ValueError(msg)
        if gzip_entry.get("bytes") != len(gzip_payload):
            msg = f"Bootstrap chunk gzip byte-size mismatch for key {chunk_key!r}."
            raise ValueError(msg)


def _enforce_bootstrap_startup_budget(manifest_datasets: dict[str, dict[str, Any]]) -> None:
    bootstrap_entry = manifest_datasets.get("heatmap_bootstrap")
    if not isinstance(bootstrap_entry, dict):
        return
    startup_bytes = 0
    for dataset_key in _BOOTSTRAP_STARTUP_DATASET_KEYS:
        entry = manifest_datasets.get(dataset_key)
        if not isinstance(entry, dict):
            continue
        size_bytes = entry.get("bytes")
        if isinstance(size_bytes, int):
            startup_bytes += size_bytes
    if startup_bytes > _BOOTSTRAP_STARTUP_MAX_BYTES:
        msg = (
            "Bootstrap startup size budget exceeded: "
            f"startup_bytes={startup_bytes} "
            f"max={_BOOTSTRAP_STARTUP_MAX_BYTES} "
            f"datasets={','.join(_BOOTSTRAP_STARTUP_DATASET_KEYS)}"
        )
        raise ValueError(msg)

    revision = bootstrap_entry.get("revision")
    if isinstance(revision, dict):
        revision["startup_bytes"] = startup_bytes
        revision["startup_budget_bytes"] = _BOOTSTRAP_STARTUP_MAX_BYTES


def _canonical_query_key(query: Mapping[str, str | None]) -> str:
    if not query:
        return ""
    canonical_entries: list[tuple[str, str]] = []
    for key, value in query.items():
        if value is None or value == "":
            continue
        canonical_entries.append((key, value))
    if not canonical_entries:
        return ""
    return "&".join(
        f"{quote(key, safe='')}={quote(value, safe='')}" for key, value in sorted(canonical_entries)
    )


def _route_snapshot_key(route: str, query: Mapping[str, str | None]) -> str:
    query_key = _canonical_query_key(query)
    return f"{route}?{query_key}" if query_key else route


def _build_route_snapshot_policies(
    *,
    heatmap_advanced_filters_supported: bool,
) -> dict[str, dict[str, Any]]:
    heatmap_policy: dict[str, Any] = {
        "ignored_query_keys": [
            "max_lat",
            "max_lon",
            "max_points",
            "min_lat",
            "min_lon",
            "zoom",
        ],
        "unsupported_query_keys": (
            [] if heatmap_advanced_filters_supported else list(_HEATMAP_ADVANCED_FILTER_QUERY_KEYS)
        ),
        "unsupported_reason": _HEATMAP_ADVANCED_FILTERS_REASON,
    }
    return {
        "/stats/transactions/heatmap": heatmap_policy,
        **_ROUTE_SNAPSHOT_STATIC_POLICIES,
    }


def _build_route_snapshot_manifest(
    manifest_datasets: dict[str, dict[str, Any]],
    *,
    heatmap_advanced_filters_supported: bool,
) -> dict[str, Any]:
    route_policies = _build_route_snapshot_policies(
        heatmap_advanced_filters_supported=heatmap_advanced_filters_supported
    )
    supported_entries: list[tuple[str, dict[str, Any]]] = []

    for route, query, dataset_key in _ROUTE_SNAPSHOT_VARIANTS:
        dataset_entry = manifest_datasets.get(dataset_key)
        if dataset_entry is None:
            continue
        route_entry: dict[str, Any] = {
            "dataset": dataset_key,
            "path": dataset_entry["path"],
            "contract_id": dataset_entry["contract_id"],
            "contract_version": dataset_entry["contract_version"],
            "contract": dataset_entry["contract"],
        }
        content_encoding = dataset_entry.get("content_encoding")
        if isinstance(content_encoding, str) and content_encoding:
            route_entry["content_encoding"] = content_encoding
        supported_entries.append(
            (
                _route_snapshot_key(route, query),
                route_entry,
            )
        )

    supported: dict[str, dict[str, Any]] = {}
    for route_key, route_entry in sorted(supported_entries):
        supported[route_key] = route_entry

    unsupported_entries: list[tuple[str, dict[str, Any]]] = []
    heatmap_dataset_available = bool(_HEATMAP_LAYER_DATASETS & set(manifest_datasets))
    for route, query, dataset_key in _ROUTE_SNAPSHOT_VARIANTS:
        if dataset_key not in manifest_datasets:
            continue
        policy = route_policies.get(route)
        if policy is None:
            continue

        unsupported_keys = policy.get("unsupported_query_keys")
        unsupported_reason = policy.get("unsupported_reason")
        if not isinstance(unsupported_keys, list):
            continue
        if not isinstance(unsupported_reason, str) or unsupported_reason == "":
            continue

        for unsupported_key in unsupported_keys:
            if not isinstance(unsupported_key, str) or unsupported_key == "":
                continue
            unsupported_query: dict[str, str] = {
                **query,
                unsupported_key: _UNSUPPORTED_QUERY_VALUE_TOKEN,
            }
            unsupported_entries.append(
                (
                    _route_snapshot_key(route, unsupported_query),
                    {
                        "route": route,
                        "query": {key: unsupported_query[key] for key in sorted(unsupported_query)},
                        "unsupported_query_keys": [unsupported_key],
                        "reason": unsupported_reason,
                    },
                )
            )

    for route, query, unsupported_keys, reason in _EXPLICIT_UNSUPPORTED_ROUTE_VARIANTS:
        if route == "/stats/transactions/heatmap" and not heatmap_dataset_available:
            continue
        unsupported_entries.append(
            (
                _route_snapshot_key(route, query),
                {
                    "route": route,
                    "query": {key: query[key] for key in sorted(query)},
                    "unsupported_query_keys": sorted(set(unsupported_keys)),
                    "reason": reason,
                },
            )
        )

    unsupported: dict[str, dict[str, Any]] = {}
    for route_key, route_entry in sorted(unsupported_entries):
        unsupported[route_key] = route_entry

    available_routes = {
        route
        for route, _, dataset_key in _ROUTE_SNAPSHOT_VARIANTS
        if dataset_key in manifest_datasets
    }
    policies = {
        route: route_policies[route]
        for route in sorted(available_routes)
        if route in route_policies
    }

    return {
        "supported": supported,
        "unsupported": unsupported,
        "policies": policies,
    }


def _build_manifest_capabilities(dataset_keys: set[str]) -> dict[str, Any]:
    heatmap_available = bool(_HEATMAP_LAYER_DATASETS & dataset_keys)
    heatmap_advanced_filters_available = (
        heatmap_available and _has_required_filterable_heatmap_assets(dataset_keys)
    )
    geo_overlays_available = {"amenities", "transit_overlay"} <= dataset_keys
    canonical_property_comparison_available = dataset_keys >= set(
        _CANONICAL_PROPERTY_COMPARISON_REQUIRED_DATASETS
    )

    return {
        "schema_version": _STATIC_CAPABILITY_SCHEMA_VERSION,
        "features": {
            "heatmap_layer": _capability_state(
                supported=heatmap_available,
                reason=_HEATMAP_LAYER_MISSING_REASON,
            ),
            "heatmap_advanced_filters": _capability_state(
                supported=heatmap_advanced_filters_available,
                reason=_HEATMAP_ADVANCED_FILTERS_REASON,
            ),
            "geo_overlays": _capability_state(
                supported=geo_overlays_available,
                reason=_GEO_OVERLAYS_MISSING_REASON,
            ),
            "listing_surface": _capability_state(
                supported=False,
                reason=_LISTING_SURFACE_REASON,
            ),
            "canonical_property_comparison": _capability_state(
                supported=canonical_property_comparison_available,
                reason=_CANONICAL_PROPERTY_COMPARISON_MISSING_REASON,
                required_datasets=_CANONICAL_PROPERTY_COMPARISON_REQUIRED_DATASETS,
            ),
        },
    }


def _has_required_filterable_heatmap_assets(dataset_keys: set[str]) -> bool:
    return dataset_keys >= _FILTERABLE_HEATMAP_REQUIRED_DATASETS


def _manifest_capability_supported(
    capabilities: Mapping[str, Any],
    *,
    feature_key: str,
) -> bool:
    features = capabilities.get("features")
    if not isinstance(features, Mapping):
        return False
    feature = features.get(feature_key)
    if not isinstance(feature, Mapping):
        return False
    return feature.get("state") == "supported"


def _capability_state(
    *,
    supported: bool,
    reason: str,
    required_datasets: tuple[ExportDatasetKey, ...] = (),
) -> dict[str, Any]:
    metadata: dict[str, Any] = {}
    if required_datasets:
        metadata["required_datasets"] = list(required_datasets)
    if supported:
        return {"state": "supported", **metadata}
    return {"state": "unsupported", "reason": reason, **metadata}


def _render_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _derive_revision_id(manifest: dict[str, Any]) -> str:
    digest = hashlib.sha256(_render_json(manifest).encode("utf-8")).hexdigest()
    return f"rev-{digest[:16]}"


def _build_active_manifest(
    *,
    revision_manifest: dict[str, Any],
    revision_id: str,
    previous_manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    previous_revision = _resolve_previous_revision_for_promotion(
        revision_id=revision_id,
        previous_manifest=previous_manifest,
    )
    datasets = revision_manifest.get("datasets")
    if not isinstance(datasets, dict):
        msg = "Revision manifest is missing dataset metadata."
        raise ValueError(msg)

    prefixed_datasets: dict[str, dict[str, Any]] = {}
    for dataset_key, dataset_entry in datasets.items():
        if not isinstance(dataset_entry, dict):
            msg = f"Invalid dataset entry for {dataset_key!r}"
            raise ValueError(msg)
        path_value = dataset_entry.get("path")
        if not isinstance(path_value, str) or not path_value:
            msg = f"Dataset {dataset_key!r} is missing a relative path."
            raise ValueError(msg)

        entry = dict(dataset_entry)
        entry["path"] = f"{_REVISIONS_DIRNAME}/{revision_id}/{path_value}"
        prefixed_datasets[dataset_key] = entry

    raw_capabilities = revision_manifest.get("capabilities")
    capabilities = (
        raw_capabilities
        if isinstance(raw_capabilities, dict)
        else _build_manifest_capabilities(set(prefixed_datasets.keys()))
    )
    heatmap_advanced_filters_supported = _manifest_capability_supported(
        capabilities,
        feature_key="heatmap_advanced_filters",
    )

    active_manifest = {
        "version": revision_manifest.get("version", 1),
        "publication": {
            "active_revision": revision_id,
            "previous_revision": previous_revision,
        },
        "datasets": prefixed_datasets,
        "route_snapshots": _build_route_snapshot_manifest(
            prefixed_datasets,
            heatmap_advanced_filters_supported=heatmap_advanced_filters_supported,
        ),
        "capabilities": capabilities,
    }
    operator_diagnostics = revision_manifest.get("operator_diagnostics")
    if isinstance(operator_diagnostics, dict):
        active_manifest["operator_diagnostics"] = operator_diagnostics
    return active_manifest


def _resolve_previous_revision_for_promotion(
    *,
    revision_id: str,
    previous_manifest: dict[str, Any] | None,
) -> str | None:
    if previous_manifest is None:
        return None
    current_active = _resolve_active_revision(previous_manifest)
    if current_active is None:
        return None
    if current_active == revision_id:
        return _resolve_previous_revision(previous_manifest)
    return current_active


def _resolve_active_revision(manifest: dict[str, Any] | None) -> str | None:
    if manifest is None:
        return None
    publication = manifest.get("publication")
    if isinstance(publication, dict):
        active = publication.get("active_revision")
        if isinstance(active, str) and active:
            return active
    return _infer_revision_id_from_manifest_paths(manifest)


def _resolve_previous_revision(manifest: dict[str, Any] | None) -> str | None:
    if manifest is None:
        return None
    publication = manifest.get("publication")
    if not isinstance(publication, dict):
        return None
    previous = publication.get("previous_revision")
    if isinstance(previous, str) and previous:
        return previous
    return None


def _infer_revision_id_from_manifest_paths(manifest: Mapping[str, Any]) -> str | None:
    datasets = manifest.get("datasets")
    if not isinstance(datasets, Mapping):
        return None
    inferred: str | None = None
    prefix = f"{_REVISIONS_DIRNAME}/"
    for entry in datasets.values():
        if not isinstance(entry, Mapping):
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
        if inferred is None:
            inferred = revision_id
            continue
        if inferred != revision_id:
            return None
    return inferred


def _promote_staged_revision(
    *,
    staged_dir: Path,
    revisions_dir: Path,
    revision_id: str,
) -> tuple[Path, bool]:
    revisions_dir.mkdir(parents=True, exist_ok=True)
    revision_dir = revisions_dir / revision_id
    if revision_dir.exists():
        shutil.rmtree(staged_dir, ignore_errors=True)
        return revision_dir, False

    try:
        staged_dir.replace(revision_dir)
    except Exception:
        shutil.rmtree(staged_dir, ignore_errors=True)
        raise
    return revision_dir, True


def _validate_manifest_integrity(*, base_dir: Path, manifest: Mapping[str, Any]) -> None:
    datasets = manifest.get("datasets")
    if not isinstance(datasets, Mapping) or len(datasets) == 0:
        msg = "Manifest is missing dataset entries."
        raise ValueError(msg)

    for dataset_key, dataset_entry in datasets.items():
        if not isinstance(dataset_entry, Mapping):
            msg = f"Manifest dataset entry for {dataset_key!r} must be an object."
            raise ValueError(msg)
        path_value = dataset_entry.get("path")
        digest = dataset_entry.get("sha256")
        byte_count = dataset_entry.get("bytes")
        if not isinstance(path_value, str) or not path_value:
            msg = f"Manifest dataset entry for {dataset_key!r} is missing path."
            raise ValueError(msg)
        if not isinstance(digest, str) or not digest:
            msg = f"Manifest dataset entry for {dataset_key!r} is missing sha256."
            raise ValueError(msg)
        if not isinstance(byte_count, int) or byte_count < 0:
            msg = f"Manifest dataset entry for {dataset_key!r} has invalid bytes."
            raise ValueError(msg)
        contract_id = dataset_entry.get("contract_id")
        contract_version = dataset_entry.get("contract_version")
        if not isinstance(contract_id, str) or not contract_id:
            msg = f"Manifest dataset entry for {dataset_key!r} is missing contract_id."
            raise ValueError(msg)
        if not isinstance(contract_version, str) or not contract_version:
            msg = f"Manifest dataset entry for {dataset_key!r} is missing contract_version."
            raise ValueError(msg)
        legacy_contract = dataset_entry.get("contract")
        if legacy_contract is not None:
            if not isinstance(legacy_contract, Mapping):
                msg = (
                    f"Manifest dataset entry for {dataset_key!r} has "
                    "non-object legacy contract metadata."
                )
                raise ValueError(msg)
            if (
                legacy_contract.get("id") != contract_id
                or legacy_contract.get("version") != contract_version
            ):
                msg = (
                    f"Manifest dataset entry for {dataset_key!r} has inconsistent "
                    "contract metadata fields."
                )
                raise ValueError(msg)

        target_path = resolve_publication_artifact_path(
            base_dir=base_dir,
            relative_path=path_value,
        )
        if not target_path.is_file():
            msg = f"Missing dataset artifact for {dataset_key!r}: {path_value}"
            raise ValueError(msg)
        content = target_path.read_bytes()
        observed_digest = hashlib.sha256(content).hexdigest()
        if observed_digest != digest:
            msg = f"Digest mismatch for dataset {dataset_key!r}: {path_value}"
            raise ValueError(msg)
        if len(content) != byte_count:
            msg = f"Byte-size mismatch for dataset {dataset_key!r}: {path_value}"
            raise ValueError(msg)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def _load_manifest_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        msg = f"Manifest at {path} is not a JSON object."
        raise ValueError(msg)
    return payload


def _validate_retention_limit(retention_limit: int) -> None:
    if retention_limit < 1:
        msg = "retention_limit must be >= 1"
        raise ValueError(msg)


def _prune_revisions(
    *,
    revisions_dir: Path,
    retention_limit: int,
    protected_revision_ids: set[str | None],
) -> None:
    if not revisions_dir.is_dir():
        return

    protected = {revision_id for revision_id in protected_revision_ids if revision_id}
    desired_keep_count = max(retention_limit, len(protected))
    candidates = sorted(
        (path for path in revisions_dir.iterdir() if path.is_dir()),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )

    keep: set[str] = set()
    for candidate in candidates:
        revision_id = candidate.name
        if revision_id in protected:
            keep.add(revision_id)
            continue
        if len(keep) < desired_keep_count:
            keep.add(revision_id)
            continue
        shutil.rmtree(candidate, ignore_errors=True)


def _resolve_git_revision() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
            cwd=_PROJECT_ROOT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    revision = result.stdout.strip()
    return revision or None


def default_output_dir() -> Path:
    return _DEFAULT_OUTPUT_DIR
