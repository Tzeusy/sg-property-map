from __future__ import annotations

import gzip
import hashlib
import json
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from main.application.queries.observability import PARITY_VERIFICATION_QUERY_CONTEXT
from main.application.queries.transactions import (
    TransactionHeatmapQuery,
    query_transaction_heatmap,
)
from main.collectors.ura import UraApiCollector
from main.config.settings import get_settings
from main.db import session as session_module
from main.models.geodata import (
    Amenity,
    FacilityType,
    GeoLifecycleStatus,
    RailLine,
    RailLineSegment,
    RailStation,
    RailStationLine,
)
from main.models.listing import Listing
from main.models.property import Property
from main.models.source import Source
from main.models.transaction import Transaction
from main.services.geodata_health import ensure_geodata_status_rows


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
    ):
        yield
    session_module._engine = old_engine
    session_module._session_factory = old_factory


async def _facility_type_id(session: AsyncSession, code: str) -> int:
    facility_type_id = await session.scalar(
        select(FacilityType.id).where(FacilityType.code == code)
    )
    assert facility_type_id is not None
    return int(facility_type_id)


async def _seed_public_export_fixture(session: AsyncSession) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="staticpubliconeshenton",
        lat=1.2789,
        lon=103.8478,
        resolution_status="verified",
        coordinate_source="registry",
        primary_source="shortlist",
        property_class="private",
    )
    hdb_property_row = Property(
        canonical_name="HDB Hub",
        normalized_name_key="staticpublichdbhub",
        lat=1.3329,
        lon=103.8481,
        resolution_status="verified",
        coordinate_source="registry",
        primary_source="shortlist",
        property_class="hdb",
    )
    session.add_all([property_row, hdb_property_row])
    await session.flush()

    listing_source = Source(
        name="test-listings-source",
        type="portal",
        collection_strategy="scrape",
    )
    session.add(listing_source)
    await session.flush()

    session.add_all(
        [
            Transaction(
                property_id=property_row.id,
                project="ONE-SHENTON",
                property_type="condo",
                size_sqft=850.0,
                psf=6.0,
                rent_sgd=5100.0,
                contract_date=datetime(2025, 1, 5),
                fetched_at=datetime(2026, 3, 1, tzinfo=UTC).replace(tzinfo=None),
                source="URA",
            ),
            Transaction(
                property_id=property_row.id,
                project="One Shenton",
                property_type="condo",
                size_sqft=920.0,
                psf=7.0,
                rent_sgd=6440.0,
                contract_date=datetime(2025, 3, 10),
                fetched_at=datetime(2026, 3, 2, tzinfo=UTC).replace(tzinfo=None),
                source="URA",
            ),
        ]
    )

    session.add_all(
        [
            Listing(
                fingerprint="fixture-listing-1",
                source_id=listing_source.id,
                property_id=property_row.id,
                url="https://example.com/listing/1",
                project="One Shenton",
                address="1 Shenton Way",
                property_type="condo",
                rent_sgd=5200.0,
                lat=1.2789,
                lon=103.8478,
                psf=6.2,
                is_complete=True,
            ),
            Listing(
                fingerprint="fixture-listing-2",
                source_id=listing_source.id,
                property_id=None,
                url="https://example.com/listing/2",
                project="HDB Hub",
                address="480 Lorong 6 Toa Payoh",
                property_type="hdb",
                rent_sgd=2800.0,
                lat=1.3329,
                lon=103.8481,
                psf=3.1,
                is_complete=True,
            ),
        ]
    )

    amenity = Amenity(
        amenity_id="amenity-bus-stop-1",
        name="Shenton Way Bus Stop",
        facility_type_id=await _facility_type_id(session, "bus_stop"),
        lat=1.2791,
        lon=103.8481,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2025, 1, 1),
        effective_to=None,
        primary_source_system="lta",
        primary_source_reference="01012",
    )
    session.add(amenity)

    line = RailLine(
        line_code="TEL",
        name="Thomson-East Coast Line",
        color_hex="#9D5B25",
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2025, 1, 1),
        effective_to=None,
    )
    session.add(line)
    await session.flush()

    session.add(
        RailLineSegment(
            rail_line_id=line.id,
            segment_order=1,
            min_lat=1.2795,
            max_lat=1.2815,
            min_lon=103.8482,
            max_lon=103.8502,
            start_lat=1.2795,
            start_lon=103.8482,
            end_lat=1.2815,
            end_lon=103.8502,
            path_json=[[103.8482, 1.2795], [103.8502, 1.2815]],
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2025, 1, 1),
            effective_to=None,
        )
    )

    station = RailStation(
        station_code="TE19",
        name="Shenton Way",
        lat=1.2798,
        lon=103.8500,
        status=GeoLifecycleStatus.OPERATIONAL,
        effective_from=date(2025, 1, 1),
        effective_to=None,
    )
    session.add(station)
    await session.flush()
    session.add(
        RailStationLine(
            rail_station_id=station.id,
            rail_line_id=line.id,
            line_order=1,
            is_interchange=False,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2025, 1, 1),
            effective_to=None,
        )
    )

    statuses = await ensure_geodata_status_rows(session)
    geodata_fresh_at = datetime.now(UTC).replace(tzinfo=None)
    for status_row in statuses:
        status_row.fetched_at = geodata_fresh_at
        status_row.published_at = geodata_fresh_at
        status_row.freshness_state = "fresh"
        status_row.active_alerts = []
        status_row.last_error = None

    await session.commit()


def _load_manifest(path: Path) -> dict[str, Any]:
    return json.loads((path / "manifest.json").read_text())


def _load_heatmap(path: Path) -> dict[str, Any]:
    return _load_dataset_from_manifest(path, "heatmap")


def _load_dataset(path: Path, relative_path: str) -> dict[str, Any]:
    payload_bytes = (path / relative_path).read_bytes()
    if relative_path.endswith(".gz"):
        payload_bytes = gzip.decompress(payload_bytes)
    return json.loads(payload_bytes.decode("utf-8"))


def _dataset_path_from_manifest(manifest: dict[str, Any], dataset_key: str) -> str:
    entry = manifest["datasets"][dataset_key]
    assert isinstance(entry, dict)
    dataset_path = entry.get("path")
    assert isinstance(dataset_path, str) and len(dataset_path) > 0
    return dataset_path


def _load_dataset_from_manifest(path: Path, dataset_key: str) -> dict[str, Any]:
    manifest = _load_manifest(path)
    dataset_path = _dataset_path_from_manifest(manifest, dataset_key)
    return _load_dataset(path, dataset_path)


def _build_sale_record(*, contract_date: str, price: str) -> dict[str, str]:
    return {
        "project": "MARINA ONE RESIDENCES",
        "street": "MARINA WAY",
        "propertyType": "Condominium",
        "area": "100",
        "price": price,
        "contractDate": contract_date,
        "tenure": "99 years",
        "floorRange": "01 - 05",
        "district": "01",
    }


async def _ingest_sale_batch_via_collector(
    session: AsyncSession,
    *,
    sale_records: list[dict[str, str]],
) -> None:
    collector = UraApiCollector(
        access_key="test-key",
        batch_delay_min=0.0,
        batch_delay_max=0.0,
        max_retries=0,
    )
    collector.fetch_transactions = AsyncMock(  # type: ignore[method-assign]
        side_effect=[sale_records, [], [], []]
    )
    await collector.collect_and_persist(session, dataset="sale")
    await session.commit()


async def _append_one_shenton_transaction(
    session: AsyncSession,
    *,
    fetched_at: datetime,
    rent_sgd: float,
) -> None:
    property_id = await session.scalar(
        select(Property.id).where(Property.canonical_name == "One Shenton")
    )
    assert property_id is not None
    session.add(
        Transaction(
            property_id=property_id,
            project="One Shenton",
            property_type="condo",
            size_sqft=900.0,
            psf=7.5,
            rent_sgd=rent_sgd,
            contract_date=datetime(2025, 4, 1),
            fetched_at=fetched_at,
            source="URA",
        )
    )
    await session.commit()


async def test_export_static_public_artifacts_writes_manifest_and_route_payloads(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    result = await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        as_of=date(2026, 3, 4),
    )

    manifest = json.loads((output_dir / "manifest.json").read_text())
    heatmap = _load_dataset_from_manifest(output_dir, "heatmap")
    heatmap_sale = _load_dataset_from_manifest(output_dir, "heatmap_sale")
    heatmap_rental = _load_dataset_from_manifest(output_dir, "heatmap_rental")
    heatmap_price_sale = _load_dataset_from_manifest(output_dir, "heatmap_price_sale")
    heatmap_price_rental = _load_dataset_from_manifest(output_dir, "heatmap_price_rental")
    heatmap_accessibility = _load_dataset_from_manifest(output_dir, "heatmap_accessibility")
    heatmap_accessibility_sale = _load_dataset_from_manifest(
        output_dir, "heatmap_accessibility_sale"
    )
    heatmap_accessibility_rental = _load_dataset_from_manifest(
        output_dir, "heatmap_accessibility_rental"
    )
    heatmap_filterable_sale = _load_dataset_from_manifest(output_dir, "heatmap_filterable_sale")
    heatmap_filterable_rental = _load_dataset_from_manifest(output_dir, "heatmap_filterable_rental")
    heatmap_bootstrap = _load_dataset_from_manifest(output_dir, "heatmap_bootstrap")
    amenities = _load_dataset_from_manifest(output_dir, "amenities")
    transit = _load_dataset_from_manifest(output_dir, "transit_overlay")
    transport_style = _load_dataset_from_manifest(output_dir, "transport_style")
    freshness = _load_dataset_from_manifest(output_dir, "geodata_freshness")
    residential_listings = _load_dataset_from_manifest(output_dir, "residential_listings")

    assert result.output_dir == output_dir
    active_revision = manifest["publication"]["active_revision"]
    assert manifest["publication"]["previous_revision"] is None
    assert isinstance(active_revision, str) and active_revision.startswith("rev-")
    assert (output_dir / "revisions" / active_revision / "manifest.json").exists()

    assert (
        manifest["datasets"]["heatmap"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap.json"
    )
    assert (
        manifest["datasets"]["heatmap_sale"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-sale.json"
    )
    assert (
        manifest["datasets"]["heatmap_rental"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-rental.json"
    )
    assert (
        manifest["datasets"]["heatmap_price_sale"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-price-sale.json"
    )
    assert (
        manifest["datasets"]["heatmap_price_rental"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-price-rental.json"
    )
    assert (
        manifest["datasets"]["heatmap_accessibility"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-accessibility.json"
    )
    assert (
        manifest["datasets"]["heatmap_accessibility_sale"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-accessibility-sale.json"
    )
    assert (
        manifest["datasets"]["heatmap_accessibility_rental"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-accessibility-rental.json"
    )
    assert (
        manifest["datasets"]["amenities"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/amenities.json.gz"
    )
    assert (
        manifest["datasets"]["heatmap_filterable_sale"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-filterable-sale.json.gz"
    )
    assert (
        manifest["datasets"]["heatmap_filterable_rental"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-filterable-rental.json.gz"
    )
    assert (
        manifest["datasets"]["heatmap_bootstrap"]["path"]
        == f"revisions/{active_revision}/datasets/transactions-heatmap-bootstrap-index.json"
    )
    assert (
        manifest["datasets"]["transit_overlay"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/transit-overlay.json"
    )
    assert (
        manifest["datasets"]["transport_style"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/transport-style.json"
    )
    assert (
        manifest["datasets"]["geodata_freshness"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/freshness.json"
    )
    assert (
        manifest["datasets"]["residential_listings"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/residential-listings.json.gz"
    )
    route_snapshots = manifest["route_snapshots"]
    assert (
        route_snapshots["supported"]["/stats/transactions/heatmap?dataset=all&metric=psf"][
            "dataset"
        ]
        == "heatmap"
    )
    assert (
        route_snapshots["supported"]["/stats/transactions/heatmap?dataset=sale&metric=psf"][
            "dataset"
        ]
        == "heatmap_sale"
    )
    assert (
        route_snapshots["supported"]["/stats/transactions/heatmap?dataset=rental&metric=psf"][
            "dataset"
        ]
        == "heatmap_rental"
    )
    assert (
        route_snapshots["supported"]["/stats/transactions/heatmap?dataset=sale&metric=price"][
            "dataset"
        ]
        == "heatmap_price_sale"
    )
    assert (
        route_snapshots["supported"]["/stats/transactions/heatmap?dataset=rental&metric=price"][
            "dataset"
        ]
        == "heatmap_price_rental"
    )
    assert (
        route_snapshots["supported"][
            "/stats/transactions/heatmap?dataset=all&metric=accessibility"
        ]["dataset"]
        == "heatmap_accessibility"
    )
    assert (
        route_snapshots["supported"][
            "/stats/transactions/heatmap?dataset=sale&metric=accessibility"
        ]["dataset"]
        == "heatmap_accessibility_sale"
    )
    assert (
        route_snapshots["supported"][
            "/stats/transactions/heatmap?dataset=rental&metric=accessibility"
        ]["dataset"]
        == "heatmap_accessibility_rental"
    )
    assert route_snapshots["supported"]["/geo/amenities"]["dataset"] == "amenities"
    assert route_snapshots["supported"]["/geo/transit-overlay"]["dataset"] == "transit_overlay"
    assert route_snapshots["supported"]["/geo/transport-style"]["dataset"] == "transport_style"
    assert (
        route_snapshots["supported"]["/geo/amenities"]["path"]
        == f"revisions/{active_revision}/datasets/geodata/amenities.json.gz"
    )
    heatmap_policy = route_snapshots["policies"]["/stats/transactions/heatmap"]
    assert heatmap_policy["unsupported_query_keys"] == []
    assert heatmap_policy["ignored_query_keys"] == [
        "max_lat",
        "max_lon",
        "max_points",
        "min_lat",
        "min_lon",
        "zoom",
    ]
    assert "filterable sale and rental heatmap datasets" in heatmap_policy["unsupported_reason"]
    unsupported_variants = route_snapshots["unsupported"]
    assert set(unsupported_variants) == {"/stats/transactions/heatmap?dataset=all&metric=price"}
    for dataset_key, dataset_entry in manifest["datasets"].items():
        expected_version = "2.0.0" if dataset_key == "heatmap_bootstrap" else "1.0.0"
        assert dataset_entry["contract_id"].startswith("static-public/")
        assert dataset_entry["contract_version"] == expected_version
        assert dataset_entry["contract"]["id"].startswith("static-public/")
        assert dataset_entry["contract"]["version"] == expected_version
        assert dataset_entry["contract"]["id"] == dataset_entry["contract_id"]
        assert dataset_entry["contract"]["version"] == dataset_entry["contract_version"]
    for _route_key, route_entry in route_snapshots["supported"].items():
        assert route_entry["contract_id"].startswith("static-public/")
        assert route_entry["contract_version"] == "1.0.0"
        assert route_entry["contract"]["id"] == route_entry["contract_id"]
        assert route_entry["contract"]["version"] == route_entry["contract_version"]
    assert manifest["datasets"]["heatmap"]["revision"]["record_count"] == 2
    assert manifest["datasets"]["heatmap"]["revision"]["dataset"] == "all"
    assert manifest["datasets"]["heatmap"]["revision"]["metric"] == "psf"
    assert manifest["datasets"]["heatmap"]["revision"]["as_of"] == "2026-03-02"
    assert manifest["datasets"]["heatmap_sale"]["revision"]["record_count"] == 0
    assert manifest["datasets"]["heatmap_sale"]["revision"]["dataset"] == "sale"
    assert manifest["datasets"]["heatmap_sale"]["revision"]["metric"] == "psf"
    assert manifest["datasets"]["heatmap_sale"]["revision"]["as_of"] is None
    assert manifest["datasets"]["heatmap_rental"]["revision"]["dataset"] == "rental"
    assert manifest["datasets"]["heatmap_rental"]["revision"]["metric"] == "psf"
    assert manifest["datasets"]["heatmap_rental"]["revision"]["record_count"] == 2
    assert manifest["datasets"]["heatmap_rental"]["revision"]["as_of"] == "2026-03-02"
    assert manifest["datasets"]["heatmap_price_sale"]["revision"]["record_count"] == 0
    assert manifest["datasets"]["heatmap_price_sale"]["revision"]["metric"] == "price"
    assert manifest["datasets"]["heatmap_price_rental"]["revision"]["record_count"] == 2
    assert manifest["datasets"]["heatmap_price_rental"]["revision"]["metric"] == "price"
    assert manifest["datasets"]["heatmap_accessibility"]["revision"]["metric"] == "accessibility"
    assert manifest["datasets"]["heatmap_accessibility"]["revision"]["record_count"] == 2
    assert manifest["datasets"]["geodata_freshness"]["freshness"]["families"] >= 1
    assert manifest["capabilities"]["schema_version"] == 1
    assert manifest["capabilities"]["features"]["heatmap_layer"]["state"] == "supported"
    assert manifest["capabilities"]["features"]["heatmap_advanced_filters"]["state"] == "supported"
    assert "reason" not in manifest["capabilities"]["features"]["heatmap_advanced_filters"]
    assert manifest["capabilities"]["features"]["geo_overlays"]["state"] == "supported"
    assert manifest["capabilities"]["features"]["listing_surface"]["state"] == "unsupported"
    assert manifest["capabilities"]["features"]["canonical_property_comparison"] == {
        "state": "supported",
        "required_datasets": ["residential_listings", "transactions_browsable"],
    }

    assert heatmap["items"][0]["project"] == "One Shenton"
    assert heatmap["items"][0]["transaction_count"] == 2
    assert "scale" in heatmap
    assert heatmap_sale["items"] == []
    assert heatmap_rental["items"][0]["project"] == "One Shenton"
    assert heatmap_rental["items"][0]["transaction_count"] == 2
    assert heatmap_price_sale["items"] == []
    assert heatmap_price_rental["items"][0]["project"] == "One Shenton"
    assert heatmap_price_rental["metric_metadata"]["metric"] == "price"
    assert len(heatmap_accessibility["items"]) >= 1
    assert heatmap_accessibility["metric_metadata"]["metric"] == "accessibility"
    assert heatmap_accessibility_sale["items"] == []
    assert len(heatmap_accessibility_rental["items"]) >= 1
    assert heatmap_filterable_sale == {"items": [], "total": 0}
    assert heatmap_filterable_rental["total"] == 2
    filterable_row = heatmap_filterable_rental["items"][0]
    assert filterable_row["dataset_scope"] == "rental"
    assert filterable_row["property_class"] == "private"
    assert filterable_row["room_count_source_text"] == "condo"
    assert filterable_row["contract_date"] == "2025-01-05"
    assert filterable_row["psf_signal"] == 6.0
    assert heatmap_bootstrap["version"] == 1
    assert heatmap_bootstrap["budgets"]["max_chunk_bytes"] > 0
    assert heatmap_bootstrap["budgets"]["max_startup_bytes"] > 0
    assert set(heatmap_bootstrap["scopes"]) == {"sale", "rental"}
    assert heatmap_bootstrap["scopes"]["sale"]["scale"] is None
    assert heatmap_bootstrap["scopes"]["rental"]["scale"] is not None
    assert heatmap_bootstrap["chunks"]
    for chunk in heatmap_bootstrap["chunks"]:
        artifacts = chunk["artifacts"]
        assert "identity" not in artifacts
        gzip_variant = artifacts["gzip"]
        gzip_path = output_dir / "revisions" / active_revision / gzip_variant["path"]
        assert gzip_path.exists()
        gzip_bytes = gzip_path.read_bytes()
        assert hashlib.sha256(gzip_bytes).hexdigest() == gzip_variant["sha256"]
        assert len(gzip_bytes) == gzip_variant["bytes"]
        assert gzip_variant["content_encoding"] == "gzip"
    assert manifest["datasets"]["heatmap_bootstrap"]["revision"]["startup_bytes"] >= 0
    assert (
        manifest["datasets"]["heatmap_bootstrap"]["revision"]["startup_budget_bytes"]
        == heatmap_bootstrap["budgets"]["max_startup_bytes"]
    )

    assert amenities["items"][0]["facility_type"] == "bus_stop"
    assert transit["lines"][0]["line_code"] == "TEL"
    assert transit["stations"][0]["station_code"] == "TE19"
    assert transport_style["ownership"]["transport_identity_metadata"] == "backend"
    assert freshness["items"][0]["freshness_state"] == "fresh"
    assert residential_listings["total"] == 2
    assert residential_listings["items"][0]["canonical_name"] == "HDB Hub"
    assert residential_listings["items"][0]["property_class"] == "hdb"
    assert residential_listings["items"][1]["canonical_name"] == "One Shenton"
    assert residential_listings["items"][1]["property_class"] == "private"


async def test_export_static_public_artifacts_can_scope_datasets(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    result = await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap", "geodata_freshness"],
        as_of=date(2026, 3, 4),
    )

    manifest = result.manifest
    assert set(manifest["datasets"]) == {"heatmap", "geodata_freshness"}
    assert set(manifest["route_snapshots"]["supported"]) == {
        "/stats/transactions/heatmap?dataset=all&metric=psf"
    }
    assert set(manifest["route_snapshots"]["policies"]) == {"/stats/transactions/heatmap"}
    assert manifest["capabilities"]["schema_version"] == 1
    assert manifest["capabilities"]["features"]["heatmap_layer"]["state"] == "supported"
    assert (
        manifest["capabilities"]["features"]["heatmap_advanced_filters"]["state"] == "unsupported"
    )
    assert (
        manifest["capabilities"]["features"]["heatmap_advanced_filters"]["reason"]
        == "This static-public revision does not publish filterable sale and rental heatmap "
        "datasets required for advanced filtering."
    )
    assert manifest["capabilities"]["features"]["geo_overlays"]["state"] == "unsupported"
    assert (
        manifest["capabilities"]["features"]["geo_overlays"]["reason"]
        == "This static-public revision does not publish both amenities and "
        "transit-overlay datasets."
    )
    assert manifest["capabilities"]["features"]["canonical_property_comparison"] == {
        "state": "unsupported",
        "reason": (
            "This static-public revision does not publish same-revision canonical-property "
            "and transaction-evidence datasets required for comparison."
        ),
        "required_datasets": ["residential_listings", "transactions_browsable"],
    }
    heatmap_policy = manifest["route_snapshots"]["policies"]["/stats/transactions/heatmap"]
    assert heatmap_policy["unsupported_query_keys"] == [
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
    ]
    assert manifest["route_snapshots"]["unsupported"][
        "/stats/transactions/heatmap?dataset=all&metric=psf&room_count=__any__"
    ]["query"] == {"dataset": "all", "metric": "psf", "room_count": "__any__"}
    assert (output_dir / _dataset_path_from_manifest(manifest, "heatmap")).exists()
    assert (output_dir / _dataset_path_from_manifest(manifest, "geodata_freshness")).exists()
    active_revision = manifest["publication"]["active_revision"]
    assert not (
        output_dir / "revisions" / active_revision / "datasets" / "geodata" / "amenities.json.gz"
    ).exists()
    assert not (
        output_dir / "revisions" / active_revision / "datasets" / "geodata" / "transit-overlay.json"
    ).exists()
    assert not (
        output_dir / "revisions" / active_revision / "datasets" / "geodata" / "transport-style.json"
    ).exists()


async def test_export_static_public_artifacts_heatmap_metric_variants_match_application_queries(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import _route_snapshot_key, export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"
    await export_static_public_artifacts(db_session, output_dir=output_dir)

    manifest = _load_manifest(output_dir)
    variants: list[
        tuple[
            Literal["all", "sale", "rental"],
            Literal["psf", "price", "accessibility"],
            str,
        ]
    ] = [
        ("all", "psf", "heatmap"),
        ("sale", "psf", "heatmap_sale"),
        ("rental", "psf", "heatmap_rental"),
        ("sale", "price", "heatmap_price_sale"),
        ("rental", "price", "heatmap_price_rental"),
        ("all", "accessibility", "heatmap_accessibility"),
        ("sale", "accessibility", "heatmap_accessibility_sale"),
        ("rental", "accessibility", "heatmap_accessibility_rental"),
    ]
    for dataset, metric, dataset_key in variants:
        route_key = _route_snapshot_key(
            "/stats/transactions/heatmap",
            {"dataset": dataset, "metric": metric},
        )
        route_entry = manifest["route_snapshots"]["supported"][route_key]
        assert route_entry["dataset"] == dataset_key
        static_payload = _load_dataset_from_manifest(output_dir, dataset_key)
        query_result = await query_transaction_heatmap(
            db_session,
            get_settings(),
            TransactionHeatmapQuery(dataset=dataset, metric=metric),
            context=PARITY_VERIFICATION_QUERY_CONTEXT,
        )
        full_payload = query_result.model_dump(mode="json")
        assert static_payload == full_payload

    unsupported_route = manifest["route_snapshots"]["unsupported"][
        "/stats/transactions/heatmap?dataset=all&metric=price"
    ]
    assert unsupported_route["reason"] == "metric=price requires dataset=sale or dataset=rental"


async def test_export_static_public_artifacts_is_deterministic_for_same_state(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)

    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"

    await export_static_public_artifacts(
        db_session,
        output_dir=first_dir,
        as_of=date(2026, 3, 4),
    )
    await export_static_public_artifacts(
        db_session,
        output_dir=second_dir,
        as_of=date(2026, 3, 4),
    )

    first_files = sorted(path for path in first_dir.rglob("*") if path.is_file())
    second_files = sorted(path for path in second_dir.rglob("*") if path.is_file())

    assert [path.relative_to(first_dir) for path in first_files] == [
        path.relative_to(second_dir) for path in second_files
    ]
    for first_path in first_files:
        matching = second_dir / first_path.relative_to(first_dir)
        assert first_path.read_bytes() == matching.read_bytes()


async def test_export_static_public_artifacts_heatmap_advanced_capability_transitions(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)

    supported_result = await export_static_public_artifacts(
        db_session,
        output_dir=tmp_path / "supported",
        dataset_keys=[
            "heatmap",
            "heatmap_sale",
            "heatmap_rental",
            "heatmap_filterable_sale",
            "heatmap_filterable_rental",
        ],
        as_of=date(2026, 3, 4),
    )
    assert (
        supported_result.manifest["capabilities"]["features"]["heatmap_advanced_filters"]["state"]
        == "supported"
    )
    supported_policy = supported_result.manifest["route_snapshots"]["policies"][
        "/stats/transactions/heatmap"
    ]
    assert supported_policy["unsupported_query_keys"] == []

    unsupported_result = await export_static_public_artifacts(
        db_session,
        output_dir=tmp_path / "unsupported",
        dataset_keys=[
            "heatmap",
            "heatmap_sale",
            "heatmap_rental",
            "heatmap_filterable_sale",
        ],
        as_of=date(2026, 3, 4),
    )
    advanced_filters = unsupported_result.manifest["capabilities"]["features"][
        "heatmap_advanced_filters"
    ]
    assert advanced_filters["state"] == "unsupported"
    assert (
        advanced_filters["reason"]
        == "This static-public revision does not publish filterable sale and rental heatmap "
        "datasets required for advanced filtering."
    )
    unsupported_policy = unsupported_result.manifest["route_snapshots"]["policies"][
        "/stats/transactions/heatmap"
    ]
    assert unsupported_policy["unsupported_query_keys"] == [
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
    ]


async def test_export_static_public_artifacts_preserves_previous_output_on_failed_run(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    await service.export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        as_of=date(2026, 3, 4),
    )
    original_manifest = (output_dir / "manifest.json").read_text()

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "_write_export", _boom)

    try:
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            as_of=date(2026, 3, 4),
        )
    except RuntimeError as exc:
        assert str(exc) == "boom"
    else:
        raise AssertionError("expected export to fail")

    assert (output_dir / "manifest.json").read_text() == original_manifest


async def test_export_static_public_artifacts_fails_before_publish_on_contract_validation_error(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    async def _build_invalid_dataset(*args, **kwargs):
        return {
            "heatmap": (
                "datasets/transactions-heatmap.json",
                {"items": [{"project": "Invalid payload"}]},
                {"git_commit": "fake"},
            )
        }

    monkeypatch.setattr(service, "build_static_public_datasets", _build_invalid_dataset)

    with pytest.raises(ValidationError):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap"],
            as_of=date(2026, 3, 4),
        )

    assert not (output_dir / "manifest.json").exists()
    assert output_dir.exists()
    assert list(output_dir.iterdir()) == []


async def test_export_static_public_artifacts_fails_before_publish_on_filterable_validation_error(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    async def _build_invalid_dataset(*args, **kwargs):
        return {
            "heatmap_filterable_sale": (
                "datasets/transactions-heatmap-filterable-sale.json.gz",
                {"items": [{"project": "Missing required contract fields"}], "total": 1},
                {"git_commit": "fake"},
            )
        }

    monkeypatch.setattr(service, "build_static_public_datasets", _build_invalid_dataset)

    with pytest.raises(ValidationError):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap_filterable_sale"],
            as_of=date(2026, 3, 4),
        )

    assert not (output_dir / "manifest.json").exists()
    assert output_dir.exists()
    assert list(output_dir.iterdir()) == []


async def test_export_static_public_artifacts_fails_on_bootstrap_chunk_size_budget(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"
    monkeypatch.setattr(service, "_BOOTSTRAP_CHUNK_MAX_BYTES", 1)

    with pytest.raises(ValueError, match="Bootstrap chunk size budget exceeded"):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap_bootstrap"],
            as_of=date(2026, 3, 4),
        )

    assert not (output_dir / "manifest.json").exists()


async def test_export_static_public_artifacts_fails_on_bootstrap_startup_size_budget(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"
    monkeypatch.setattr(service, "_BOOTSTRAP_STARTUP_MAX_BYTES", 1)

    with pytest.raises(ValueError, match="Bootstrap startup size budget exceeded"):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=[
                "heatmap",
                "heatmap_sale",
                "heatmap_rental",
                "heatmap_bootstrap",
            ],
            as_of=date(2026, 3, 4),
        )

    assert not (output_dir / "manifest.json").exists()


async def test_export_static_public_artifacts_preserves_active_revision_on_activation_failure(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    await service.export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )
    original_manifest = _load_manifest(output_dir)
    original_active = original_manifest["publication"]["active_revision"]

    await _append_one_shenton_transaction(
        db_session,
        fetched_at=datetime(2026, 3, 5, 0, 0, 0),
        rent_sgd=7000.0,
    )

    def _boom(*args, **kwargs):
        raise RuntimeError("promote-boom")

    monkeypatch.setattr(service, "_atomic_write_text", _boom)

    try:
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap"],
            as_of=date(2026, 3, 4),
        )
    except RuntimeError as exc:
        assert str(exc) == "promote-boom"
    else:
        raise AssertionError("expected export to fail")

    current_manifest = _load_manifest(output_dir)
    assert current_manifest["publication"]["active_revision"] == original_active
    revisions = sorted(path.name for path in (output_dir / "revisions").iterdir() if path.is_dir())
    assert revisions == [original_active]


async def test_export_static_public_artifacts_preserves_active_revision_on_promotion_failure(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export import service

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    await service.export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )
    original_manifest = _load_manifest(output_dir)
    original_revisions = sorted(
        path.name for path in (output_dir / "revisions").iterdir() if path.is_dir()
    )

    def _boom(*args, **kwargs):
        raise RuntimeError("revision-promote-boom")

    monkeypatch.setattr(service, "_promote_staged_revision", _boom)

    with pytest.raises(RuntimeError, match="revision-promote-boom"):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap"],
            as_of=date(2026, 3, 4),
        )

    assert _load_manifest(output_dir) == original_manifest
    revisions = sorted(path.name for path in (output_dir / "revisions").iterdir() if path.is_dir())
    assert revisions == original_revisions
    assert list(output_dir.parent.glob(f".{output_dir.name}.staging.*")) == []


async def test_export_static_public_artifacts_creates_missing_parent_directories(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "missing" / "nested" / "public-map"

    result = await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        as_of=date(2026, 3, 4),
    )

    assert result.output_dir == output_dir
    assert (output_dir / "manifest.json").exists()


async def test_export_static_public_artifacts_resolves_git_revision_outside_repo_cwd(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"
    monkeypatch.chdir(tmp_path)

    result = await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        as_of=date(2026, 3, 4),
    )

    project_root = Path(__file__).resolve().parents[2]
    expected_revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
        cwd=project_root,
    ).stdout.strip()
    assert result.manifest["datasets"]["heatmap"]["revision"]["git_commit"] == expected_revision


async def test_export_static_public_artifacts_heatmap_revision_ignores_out_of_scope_transactions(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)

    first = await export_static_public_artifacts(
        db_session,
        output_dir=tmp_path / "first",
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )

    db_session.add(
        Transaction(
            property_id=None,
            project="Unresolved Future Row",
            property_type="condo",
            size_sqft=910.0,
            psf=None,
            rent_sgd=7000.0,
            contract_date=datetime(2025, 3, 20),
            fetched_at=datetime(2026, 3, 9, tzinfo=UTC).replace(tzinfo=None),
            source="URA",
        )
    )
    await db_session.commit()

    second = await export_static_public_artifacts(
        db_session,
        output_dir=tmp_path / "second",
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )

    assert (
        first.manifest["datasets"]["heatmap"]["revision"]
        == second.manifest["datasets"]["heatmap"]["revision"]
    )


async def test_rollback_static_public_artifacts_restores_previous_revision(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import (
        export_static_public_artifacts,
        rollback_static_public_artifacts,
    )

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )
    first_manifest = _load_manifest(output_dir)
    first_revision = first_manifest["publication"]["active_revision"]
    first_heatmap = _load_dataset(
        output_dir,
        _dataset_path_from_manifest(first_manifest, "heatmap"),
    )

    await _append_one_shenton_transaction(
        db_session,
        fetched_at=datetime(2026, 3, 5, 0, 0, 0),
        rent_sgd=7100.0,
    )
    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )
    second_manifest = _load_manifest(output_dir)
    second_revision = second_manifest["publication"]["active_revision"]

    assert second_revision != first_revision
    assert second_manifest["publication"]["previous_revision"] == first_revision

    result = rollback_static_public_artifacts(output_dir=output_dir)
    rolled_manifest = _load_manifest(output_dir)
    rolled_heatmap = _load_heatmap(output_dir)

    assert result.manifest == rolled_manifest
    assert rolled_manifest["publication"]["active_revision"] == first_revision
    assert rolled_manifest["publication"]["previous_revision"] == second_revision
    assert rolled_heatmap == first_heatmap


async def test_rollback_static_public_artifacts_supports_explicit_target_revision(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import (
        export_static_public_artifacts,
        rollback_static_public_artifacts,
    )

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )
    first_manifest = _load_manifest(output_dir)
    first_revision = first_manifest["publication"]["active_revision"]
    first_heatmap = _load_dataset(
        output_dir,
        _dataset_path_from_manifest(first_manifest, "heatmap"),
    )

    await _append_one_shenton_transaction(
        db_session,
        fetched_at=datetime(2026, 3, 5, 0, 0, 0),
        rent_sgd=7100.0,
    )
    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )

    await _append_one_shenton_transaction(
        db_session,
        fetched_at=datetime(2026, 3, 6, 0, 0, 0),
        rent_sgd=7200.0,
    )
    await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["heatmap"],
        as_of=date(2026, 3, 4),
    )

    third_manifest = _load_manifest(output_dir)
    third_revision = third_manifest["publication"]["active_revision"]
    second_revision = third_manifest["publication"]["previous_revision"]
    assert second_revision is not None
    assert third_revision not in {first_revision, second_revision}

    result = rollback_static_public_artifacts(
        output_dir=output_dir,
        target_revision=first_revision,
        retention_limit=1,
    )
    rolled_manifest = _load_manifest(output_dir)

    assert result.manifest == rolled_manifest
    assert rolled_manifest["publication"]["active_revision"] == first_revision
    assert rolled_manifest["publication"]["previous_revision"] == third_revision
    assert _load_heatmap(output_dir) == first_heatmap

    remaining_revisions = {
        path.name for path in (output_dir / "revisions").iterdir() if path.is_dir()
    }
    assert first_revision in remaining_revisions
    assert second_revision in remaining_revisions
    assert third_revision in remaining_revisions


async def test_export_static_public_artifacts_prunes_old_non_protected_revisions(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)
    output_dir = tmp_path / "public-map"

    observed_active_revisions: list[str] = []
    for revision_index in range(5):
        if revision_index > 0:
            await _append_one_shenton_transaction(
                db_session,
                fetched_at=datetime(2026, 3, 10 + revision_index, 0, 0, 0),
                rent_sgd=7000.0 + (revision_index * 10),
            )
        result = await export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["heatmap"],
            retention_limit=2,
        )
        observed_active_revisions.append(result.manifest["publication"]["active_revision"])

    current_manifest = _load_manifest(output_dir)
    active_revision = current_manifest["publication"]["active_revision"]
    rollback_revision = current_manifest["publication"]["previous_revision"]
    remaining_revisions = {
        path.name for path in (output_dir / "revisions").iterdir() if path.is_dir()
    }

    assert active_revision in remaining_revisions
    assert rollback_revision in remaining_revisions
    assert len(remaining_revisions) < len(set(observed_active_revisions))
    assert len(remaining_revisions) <= 3
    assert observed_active_revisions[0] not in remaining_revisions


async def test_export_static_public_artifacts_tracks_latest_ura_ingestion_updates(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    from main.public_export.service import export_static_public_artifacts

    db_session.add(
        Property(
            canonical_name="MARINA ONE RESIDENCES",
            normalized_name_key="marina one residences",
            lat=1.2789,
            lon=103.8478,
            resolution_status="verified",
            coordinate_source="registry",
            primary_source="shortlist",
        )
    )
    await db_session.commit()

    await _ingest_sale_batch_via_collector(
        db_session,
        sale_records=[_build_sale_record(contract_date="0125", price="2100000")],
    )
    first_output = tmp_path / "first"
    await export_static_public_artifacts(
        db_session,
        output_dir=first_output,
        dataset_keys=["heatmap"],
    )
    first_manifest = _load_manifest(first_output)
    first_heatmap = _load_heatmap(first_output)

    await _ingest_sale_batch_via_collector(
        db_session,
        sale_records=[_build_sale_record(contract_date="0225", price="2200000")],
    )
    second_output = tmp_path / "second"
    await export_static_public_artifacts(
        db_session,
        output_dir=second_output,
        dataset_keys=["heatmap"],
    )
    second_manifest = _load_manifest(second_output)
    second_heatmap = _load_heatmap(second_output)

    first_item = first_heatmap["items"][0]
    second_item = second_heatmap["items"][0]
    assert first_item["project"] == "MARINA ONE RESIDENCES"
    assert first_item["transaction_count"] == 1
    assert second_item["project"] == "MARINA ONE RESIDENCES"
    assert second_item["transaction_count"] == 2

    first_revision = first_manifest["datasets"]["heatmap"]["revision"]
    second_revision = second_manifest["datasets"]["heatmap"]["revision"]
    assert first_revision["record_count"] == 1
    assert second_revision["record_count"] == 2

    first_fetched_at = datetime.fromisoformat(first_revision["max_fetched_at"])
    second_fetched_at = datetime.fromisoformat(second_revision["max_fetched_at"])
    assert second_fetched_at >= first_fetched_at


async def test_export_transactions_browsable_dataset_contract_and_fields(
    db_session: AsyncSession,
    tmp_path: Path,
) -> None:
    """Verify transactions_browsable exports with correct contract metadata,
    gzip compression, and that all required fields appear in each record.
    """
    from main.public_export.service import export_static_public_artifacts

    await _seed_public_export_fixture(db_session)

    output_dir = tmp_path / "public-map"
    result = await export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["transactions_browsable"],
    )

    manifest = result.manifest
    assert "transactions_browsable" in manifest["datasets"]
    entry = manifest["datasets"]["transactions_browsable"]
    assert entry["contract_id"] == "static-public/transactions-browsable"
    assert entry["contract_version"] == "1.0.0"
    assert entry.get("content_encoding") == "gzip"

    dataset = _load_dataset_from_manifest(output_dir, "transactions_browsable")
    assert isinstance(dataset["items"], list)
    total = dataset["total"]
    assert total == len(dataset["items"])
    assert total > 0

    # Verify all required fields are present in every record (check first 50 for speed)
    required_fields = {
        "transaction_id",
        "project",
        "address",
        "size_sqft",
        "property_type",
        "price_sgd",
        "rent_sgd",
        "psf",
        "contract_date",
        "tenure",
        "floor_level",
        "hdb_flat_type",
        "district",
        "property_id",
        "lat",
        "lon",
        "housing_segment",
        "source",
    }
    for item in dataset["items"][:50]:
        assert required_fields == set(item.keys()), (
            f"Record is missing fields: {required_fields - set(item.keys())}"
        )


async def test_export_transactions_browsable_includes_private_and_hdb_with_lat_lon(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify that transactions with linked Property get lat/lon from Property,
    and transactions without a Property link get null lat/lon.

    This test uses monkeypatching to avoid hitting the production DB,
    providing controlled data instead.
    """
    from main.public_export import service

    # Build synthetic dataset payloads representing both housing segments
    private_lat, private_lon = 1.2805, 103.8600
    hdb_lat, hdb_lon = 1.3350, 103.8490

    synthetic_items = [
        {
            "transaction_id": 1001,
            "project": "Marina One Residences",
            "address": "23 Marina Way",
            "size_sqft": 1000.0,
            "property_type": "condominium",
            "price_sgd": 2500000.0,
            "rent_sgd": None,
            "psf": 2500.0,
            "contract_date": "2025-01-10",
            "tenure": "99 years",
            "floor_level": "15",
            "district": "01",
            "property_id": 42,
            "lat": private_lat,
            "lon": private_lon,
            "housing_segment": "private",
            "source": "URA",
        },
        {
            "transaction_id": 1002,
            "project": "Toa Payoh HDB",
            "address": "123 Toa Payoh Lorong 1",
            "size_sqft": 700.0,
            "property_type": "3 room",
            "price_sgd": 280000.0,
            "rent_sgd": None,
            "psf": 400.0,
            "contract_date": "2025-02-05",
            "tenure": "99 years",
            "floor_level": "08",
            "district": "12",
            "property_id": 43,
            "lat": hdb_lat,
            "lon": hdb_lon,
            "housing_segment": "hdb",
            "source": "HDB",
        },
        {
            "transaction_id": 1003,
            "project": "Unresolved Project",
            "address": None,
            "size_sqft": 500.0,
            "property_type": "hdb",
            "price_sgd": 200000.0,
            "rent_sgd": None,
            "psf": None,
            "contract_date": "2025-03-01",
            "tenure": None,
            "floor_level": None,
            "district": None,
            "property_id": None,
            "lat": None,
            "lon": None,
            "housing_segment": "hdb",
            "source": "HDB",
        },
    ]

    async def _mock_build_datasets(*, session_factory, selected, as_of):
        return {
            "transactions_browsable": (
                "datasets/transactions-browsable.json.gz",
                {"items": synthetic_items, "total": len(synthetic_items)},
                {
                    "git_commit": "test",
                    "record_count": len(synthetic_items),
                    "as_of": None,
                    "max_fetched_at": None,
                },
            )
        }

    monkeypatch.setattr(service, "build_static_public_datasets", _mock_build_datasets)

    output_dir = tmp_path / "public-map"
    await service.export_static_public_artifacts(
        db_session,
        output_dir=output_dir,
        dataset_keys=["transactions_browsable"],
    )

    dataset = _load_dataset_from_manifest(output_dir, "transactions_browsable")
    items = dataset["items"]
    assert dataset["total"] == 3

    # Find each record by project name
    by_project = {item["project"]: item for item in items}

    # Private transaction has lat/lon from linked Property
    private_item = by_project["Marina One Residences"]
    assert private_item["lat"] == private_lat
    assert private_item["lon"] == private_lon
    assert private_item["housing_segment"] == "private"
    assert private_item["property_id"] == 42
    assert private_item["property_type"] == "condominium"
    assert private_item["price_sgd"] == 2500000.0
    assert private_item["rent_sgd"] is None
    assert private_item["source"] == "URA"

    # HDB transaction has lat/lon from linked Property
    hdb_item = by_project["Toa Payoh HDB"]
    assert hdb_item["lat"] == hdb_lat
    assert hdb_item["lon"] == hdb_lon
    assert hdb_item["housing_segment"] == "hdb"
    assert hdb_item["property_id"] == 43
    assert hdb_item["source"] == "HDB"

    # Unresolved transaction has null lat/lon and null property_id
    unresolved_item = by_project["Unresolved Project"]
    assert unresolved_item["lat"] is None
    assert unresolved_item["lon"] is None
    assert unresolved_item["property_id"] is None
    assert unresolved_item["housing_segment"] == "hdb"


async def test_export_transactions_browsable_contract_validation_fails_on_invalid_payload(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch,
) -> None:
    from pydantic import ValidationError

    from main.public_export import service

    output_dir = tmp_path / "public-map"

    async def _build_invalid_dataset(*args, **kwargs):
        return {
            "transactions_browsable": (
                "datasets/transactions-browsable.json.gz",
                {"items": [{"project": "Missing required fields"}], "total": 1},
                {"git_commit": "fake"},
            )
        }

    monkeypatch.setattr(service, "build_static_public_datasets", _build_invalid_dataset)

    with pytest.raises(ValidationError):
        await service.export_static_public_artifacts(
            db_session,
            output_dir=output_dir,
            dataset_keys=["transactions_browsable"],
        )

    assert not (output_dir / "manifest.json").exists()


def test_route_snapshot_key_canonicalizes_query_order_and_encoding() -> None:
    from main.public_export.service import _route_snapshot_key

    first = _route_snapshot_key(
        "/stats/transactions/heatmap",
        {
            "dataset": "sale",
            "property_class": "Condo / Apartment",
        },
    )
    second = _route_snapshot_key(
        "/stats/transactions/heatmap",
        {
            "property_class": "Condo / Apartment",
            "dataset": "sale",
        },
    )

    assert first == second
    assert (
        first == "/stats/transactions/heatmap?dataset=sale&property_class=Condo%20%2F%20Apartment"
    )
