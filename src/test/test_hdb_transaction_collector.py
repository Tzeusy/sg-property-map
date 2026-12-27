"""Tests for HDB transaction normalization and persistence."""

from __future__ import annotations

from typing import Any, Literal, cast

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.exc import InterfaceError
from sqlalchemy.ext.asyncio import AsyncSession

from main.collectors.hdb_transactions import HdbTransactionCollector
from main.models.geocode_cache import GeocodeCache
from main.models.transaction import Transaction
from main.services.geocoding import GeocodeResolutionDiagnostics, GeocodingService, GeoResult
from main.services.hdb_source_registry import (
    HDB_RENTAL_DATASET_ID,
    HDB_RESALE_DATASET_ID,
    HdbSourceDefinition,
)
from main.services.property_resolver import PropertyResolver


class _StubGeocodingService(GeocodingService):
    def __init__(self, result: GeoResult | None) -> None:
        async def _unexpected_network(_request: httpx.Request) -> httpx.Response:
            msg = "Unexpected network call in stub geocoder"
            raise AssertionError(msg)

        super().__init__(
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(_unexpected_network))
        )
        self._result = result

    async def resolve_with_diagnostics(
        self,
        session: AsyncSession,
        project: str | None,
        address: str | None,
    ) -> GeocodeResolutionDiagnostics:
        del session, project, address
        return GeocodeResolutionDiagnostics(
            result=self._result,
            onemap_attempted=False,
            onemap_succeeded=False,
            nominatim_attempted=False,
            nominatim_succeeded=False,
        )


class _CountingGeocodingService(_StubGeocodingService):
    def __init__(self, result: GeoResult | None) -> None:
        super().__init__(result=result)
        self.resolve_calls = 0

    async def resolve_with_diagnostics(
        self,
        session: AsyncSession,
        project: str | None,
        address: str | None,
    ) -> GeocodeResolutionDiagnostics:
        self.resolve_calls += 1
        return await super().resolve_with_diagnostics(session, project, address)


def _hdb_source(dataset_family: Literal["rental", "resale"]) -> HdbSourceDefinition:
    if dataset_family == "rental":
        dataset_id = HDB_RENTAL_DATASET_ID
        name = "HDB Rental"
    else:
        dataset_id = HDB_RESALE_DATASET_ID
        name = "HDB Resale"

    return HdbSourceDefinition(
        source_key=f"hdb_{dataset_family}",
        source_name=name,
        source_identifier=f"hdb-public-housing:{dataset_id}",
        dataset_id=dataset_id,
        dataset_family=dataset_family,
        extraction_method="datastore_search",
        refresh_cadence="monthly",
        license_name="Singapore Open Data Licence",
        license_url="https://data.gov.sg/open-data-licence",
        required_columns=("town",),
    )


def _sample_resale_row() -> dict[str, Any]:
    return {
        "month": "2025-01",
        "town": "QUEENSTOWN",
        "flat_type": "4 ROOM",
        "block": "123",
        "street_name": "ANG MO KIO AVE 4",
        "storey_range": "10 TO 12",
        "floor_area_sqm": "92",
        "flat_model": "Model A",
        "lease_commence_date": "2005",
        "remaining_lease": "79 years 11 months",
        "resale_price": "620000",
    }


def _sample_rental_row() -> dict[str, Any]:
    return {
        "rent_approval_date": "2025-01",
        "town": "QUEENSTOWN",
        "flat_type": "3 ROOM",
        "block": "456",
        "street_name": "COMMONWEALTH AVE",
        "monthly_rent": "3200",
    }


async def test_normalize_resale_row_sets_buy_and_preserves_hdb_context(db_session) -> None:
    collector = HdbTransactionCollector(
        geocoding_service=_StubGeocodingService(result=GeoResult(1.333, 103.777, "mock", 0.95))
    )

    txn = await collector.normalize_transaction(
        db_session,
        raw=_sample_resale_row(),
        source=_hdb_source("resale"),
    )

    assert txn.property_type == "buy"
    assert txn.price_sgd == 620000.0
    assert txn.rent_sgd is None
    assert txn.hdb_town == "QUEENSTOWN"
    assert txn.hdb_flat_type == "4 ROOM"
    assert txn.hdb_block == "123"
    assert txn.hdb_street_name == "ANG MO KIO AVE 4"
    assert txn.hdb_storey_range == "10 TO 12"
    assert txn.hdb_lease_commence_date == "2005"
    assert txn.hdb_remaining_lease == "79 years 11 months"
    assert txn.lease_commence_year == 2005
    assert txn.lease_total_years == 99
    assert txn.location_resolution_status == "block_geocoded"
    assert txn.lat == 1.333
    assert txn.lon == 103.777
    assert txn.source_identifier == f"hdb-public-housing:{HDB_RESALE_DATASET_ID}"
    assert txn.source_dataset_id == HDB_RESALE_DATASET_ID
    assert txn.housing_segment == "hdb"


async def test_normalize_rental_row_sets_rent_and_town_fallback_when_block_lookup_misses(
    db_session,
) -> None:
    collector = HdbTransactionCollector(geocoding_service=_StubGeocodingService(result=None))

    txn = await collector.normalize_transaction(
        db_session,
        raw=_sample_rental_row(),
        source=_hdb_source("rental"),
    )

    assert txn.property_type == "rent"
    assert txn.rent_sgd == 3200.0
    assert txn.price_sgd is None
    # Rental rows don't include lease commencement data
    assert txn.lease_commence_year is None
    assert txn.lease_total_years is None
    assert txn.location_resolution_status == "town_fallback"
    assert txn.lat is not None
    assert txn.lon is not None


async def test_collect_and_persist_dedups_and_keeps_source_attribution_queryable(
    db_session,
) -> None:
    collector = HdbTransactionCollector(
        geocoding_service=_StubGeocodingService(result=GeoResult(1.321, 103.881, "mock", 0.91))
    )
    source = _hdb_source("resale")
    rows = [_sample_resale_row(), _sample_resale_row()]

    result = await collector.collect_and_persist(db_session, source=source, rows=rows)
    await db_session.flush()

    assert result.total_fetched == 2
    assert result.inserted == 1
    assert result.duplicates_skipped == 1

    persisted = (
        await db_session.execute(
            select(Transaction).where(Transaction.source_identifier == source.source_identifier)
        )
    ).scalars().all()

    assert len(persisted) == 1
    assert persisted[0].source_dataset_id == HDB_RESALE_DATASET_ID
    assert persisted[0].housing_segment == "hdb"


async def test_normalize_marks_unresolved_when_block_and_town_fallback_are_missing(
    db_session,
) -> None:
    collector = HdbTransactionCollector(geocoding_service=_StubGeocodingService(result=None))
    row = _sample_rental_row()
    row["town"] = "UNKNOWN-TOWN"

    txn = await collector.normalize_transaction(
        db_session,
        raw=row,
        source=_hdb_source("rental"),
    )

    assert txn.location_resolution_status == "unresolved"
    assert txn.lat is None
    assert txn.lon is None


async def test_normalize_reuses_geocode_cache_for_block_level_address(db_session) -> None:
    async def _unexpected_network(_request: httpx.Request) -> httpx.Response:
        msg = "Unexpected external geocode request during cache-hit scenario"
        raise AssertionError(msg)

    geocode_client = httpx.AsyncClient(transport=httpx.MockTransport(_unexpected_network))
    geocoding_service = GeocodingService(http_client=geocode_client)
    collector = HdbTransactionCollector(geocoding_service=geocoding_service)

    db_session.add(
        GeocodeCache(
            lookup_key="123 ang mo kio ave 4, singapore",
            project=None,
            address="123 ANG MO KIO AVE 4, Singapore",
            lat=1.3001,
            lon=103.8002,
            provider="cache",
            confidence=0.99,
        )
    )
    await db_session.commit()

    txn = await collector.normalize_transaction(
        db_session,
        raw=_sample_resale_row(),
        source=_hdb_source("resale"),
    )

    assert txn.location_resolution_status == "block_geocoded"
    assert txn.lat == 1.3001
    assert txn.lon == 103.8002

    await geocoding_service.close()


async def test_collect_and_persist_geocodes_once_per_unique_block_street(db_session) -> None:
    geocoder = _CountingGeocodingService(result=GeoResult(1.333, 103.777, "mock", 0.95))
    collector = HdbTransactionCollector(geocoding_service=geocoder)
    source = _hdb_source("rental")

    row_a = _sample_rental_row()
    row_b = {**_sample_rental_row(), "rent_approval_date": "2025-02", "monthly_rent": "3300"}
    result = await collector.collect_and_persist(db_session, source=source, rows=[row_a, row_b])

    assert result.total_fetched == 2
    assert result.inserted == 2
    assert geocoder.resolve_calls == 1

    await geocoder.close()


async def test_collect_and_persist_retries_property_resolution_after_interface_error(
    db_session,
    monkeypatch,
) -> None:
    collector = HdbTransactionCollector(
        geocoding_service=_StubGeocodingService(result=GeoResult(1.321, 103.881, "mock", 0.91))
    )
    source = _hdb_source("resale")
    calls = 0
    original_resolve = PropertyResolver.resolve

    async def _flaky_resolve(
        self: PropertyResolver,
        session: AsyncSession,
        *,
        project_name: str,
        source_system: str,
        unresolved_status: str = "unresolved",
    ):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise InterfaceError(
                "SELECT property_aliases ...",
                {"normalized_alias_key": project_name},
                Exception("connection is closed"),
            )
        return await original_resolve(
            self,
            session,
            project_name=project_name,
            source_system=source_system,
            unresolved_status=unresolved_status,
        )

    monkeypatch.setattr(PropertyResolver, "resolve", _flaky_resolve)

    result = await collector.collect_and_persist(
        db_session,
        source=source,
        rows=[_sample_resale_row()],
    )
    await db_session.flush()

    assert result.total_fetched == 1
    assert result.inserted == 1
    assert calls == 2


# --- Wave 1 regression tests (S5-04 town_fallback coord promotion + rollback/retry safety) ---


async def test_hdb_collect_and_persist_skips_town_fallback_and_handles_rollback_safely(
    monkeypatch,
) -> None:
    from sqlalchemy.exc import PendingRollbackError

    import main.collectors.hdb_transactions as hdb_module
    from main.services.property_resolver import PropertyResolution

    promoted_coords: list[dict[str, Any]] = []

    class _FakeResult:
        def all(self) -> list[object]:
            return []

    class _FakeSession:
        def __init__(self, *, in_tx: bool = False, new_objs: set[object] | None = None) -> None:
            self._in_tx = in_tx
            self.new: set[object] = set(new_objs or ())
            self.dirty: set[object] = set()
            self.deleted: set[object] = set()
            self.rollback_calls = 0
            self.invalidated = False

        def in_transaction(self) -> bool:
            return self._in_tx

        async def execute(self, _stmt: object, *_args: object, **_kwargs: object) -> _FakeResult:
            if self.invalidated:
                raise PendingRollbackError("session transaction is invalidated")
            self._in_tx = True
            return _FakeResult()

        async def rollback(self) -> None:
            self.rollback_calls += 1
            self.invalidated = False
            self._in_tx = False
            self.new.clear()

    async def _noop(*_args: object, **_kwargs: object) -> None:
        return None

    async def _record_coords(_session: object, **kwargs: Any) -> None:
        promoted_coords.append(kwargs)

    monkeypatch.setattr(hdb_module, "promote_property_class", _noop)
    monkeypatch.setattr(hdb_module, "promote_property_tenure", _noop)
    monkeypatch.setattr(hdb_module, "promote_property_coordinates", _record_coords)

    # 1. Clean session: closes read-only snapshot tx before HTTP geocoding, does NOT promote
    # town_fallback centroids, and cleanly recovers via rollback() when a dropped connection
    # invalidates the session on the first resolve() (avoiding PendingRollbackError).
    resolve_calls = 0

    async def _flaky_resolve(
        _self: PropertyResolver,
        session: AsyncSession,
        *,
        project_name: str,
        source_system: str,
        unresolved_status: str = "unresolved",
    ) -> PropertyResolution:
        nonlocal resolve_calls
        del source_system, unresolved_status
        fake_sess = cast(Any, session)
        if fake_sess.invalidated:
            raise PendingRollbackError("retry attempted without clearing invalidated transaction")
        resolve_calls += 1
        if resolve_calls == 1:
            fake_sess.invalidated = True
            raise InterfaceError("SELECT ...", {}, Exception("connection dropped"))
        return PropertyResolution(
            property_id=101 if "123" in project_name else 202,
            matched_by="exact_canonical",
            created=False,
            resolution_status="verified",
        )

    monkeypatch.setattr(PropertyResolver, "resolve", _flaky_resolve)

    clean_session = _FakeSession(in_tx=False)
    fallback_collector = HdbTransactionCollector(
        geocoding_service=_StubGeocodingService(result=None)
    )
    res_fallback = await fallback_collector.collect_and_persist(
        cast(AsyncSession, clean_session),
        source=_hdb_source("rental"),
        rows=[_sample_rental_row()],
    )
    assert res_fallback.inserted == 1
    assert resolve_calls == 2
    assert promoted_coords == []
    # 1 rollback to close read-only snapshot before geocoding + 1 rollback to clear invalidated tx.
    assert clean_session.rollback_calls == 2

    # 2. Caller session with uncommitted writes: NEVER calls rollback(); promotes block_geocoded.
    caller_session = _FakeSession(in_tx=True, new_objs={object()})
    geocoded_collector = HdbTransactionCollector(
        geocoding_service=_StubGeocodingService(result=GeoResult(1.333, 103.777, "mock", 0.95))
    )
    res_geo = await geocoded_collector.collect_and_persist(
        cast(AsyncSession, caller_session),
        source=_hdb_source("resale"),
        rows=[_sample_resale_row()],
    )
    assert res_geo.inserted == 1
    assert len(promoted_coords) == 1
    assert promoted_coords[0]["lat"] == pytest.approx(1.333)
    assert promoted_coords[0]["lon"] == pytest.approx(103.777)
    assert caller_session.rollback_calls == 0

    # 3. Caller session with active uncommitted writes encountering InterfaceError must fail
    # visibly without calling session.rollback() (caller owns transaction rollback).
    resolve_calls = 0
    caller_fail_session = _FakeSession(in_tx=True, new_objs={object()})
    with pytest.raises(InterfaceError):
        await geocoded_collector.collect_and_persist(
            cast(AsyncSession, caller_fail_session),
            source=_hdb_source("resale"),
            rows=[_sample_resale_row()],
        )
    assert caller_fail_session.rollback_calls == 0
    assert len(caller_fail_session.new) == 1
