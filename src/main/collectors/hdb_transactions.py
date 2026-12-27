"""HDB transaction normalization and persistence with deterministic location fallback."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import insert, select
from sqlalchemy.exc import InterfaceError
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.logging import get_logger
from main.models.transaction import Transaction
from main.services.geocoding import GeocodingService
from main.services.hdb_source_registry import HdbSourceDefinition
from main.services.hdb_towns import HDB_TOWN_CENTROIDS
from main.services.property_resolver import (
    PropertyResolution,
    PropertyResolver,
    promote_property_class,
    promote_property_coordinates,
    promote_property_tenure,
)

logger = get_logger(__name__, portal="HDB")

_SQM_TO_SQFT = 10.7639
_HDB_LEASE_TOTAL_YEARS = 99
_MONTH_PATTERN = re.compile(r"^(?P<year>\d{4})-(?P<month>\d{1,2})(?:-\d{1,2})?$")

HdbLocationResolutionStatus = Literal["block_geocoded", "town_fallback", "unresolved"]

_TOWN_ALIASES: dict[str, str] = {
    "KALLANG WHAMPOA": "KALLANG/WHAMPOA",
}


@dataclass(slots=True, frozen=True)
class HdbTransactionSyncResult:
    """Summary of one HDB dataset persistence run."""

    inserted: int = 0
    total_fetched: int = 0
    duplicates_skipped: int = 0


class HdbTransactionCollector:
    """Normalize HDB transaction rows and persist deduplicated records."""

    def __init__(self, geocoding_service: GeocodingService | None = None) -> None:
        if geocoding_service is None:
            owned = GeocodingService()
            self._geocoding: GeocodingService = owned
            self._owned_geocoding: GeocodingService | None = owned
        else:
            self._geocoding = geocoding_service
            self._owned_geocoding = None

    async def close(self) -> None:
        """Close internally owned geocoding resources."""
        if self._owned_geocoding is not None:
            await self._owned_geocoding.close()

    async def normalize_transaction(
        self,
        session: AsyncSession,
        *,
        raw: dict[str, Any],
        source: HdbSourceDefinition,
        location_cache: dict[
            tuple[str | None, str | None, str | None, str | None],
            tuple[float | None, float | None, HdbLocationResolutionStatus],
        ]
        | None = None,
    ) -> Transaction:
        """Normalize one HDB row into a transaction record."""
        town = _clean_text(raw.get("town"))
        block = _clean_text(raw.get("block"))
        street_name = _clean_text(raw.get("street_name"))
        flat_type = _clean_text(raw.get("flat_type"))
        storey_range = _clean_text(raw.get("storey_range"))
        lease_commence_date = _clean_text(raw.get("lease_commence_date"))
        remaining_lease = _clean_text(raw.get("remaining_lease"))
        flat_model = _clean_text(raw.get("flat_model"))
        planning_area = _clean_text(raw.get("planning_area"))

        project = _build_project_label(block=block, street_name=street_name, town=town)
        address = _build_address(block=block, street_name=street_name, town=town)

        if source.dataset_family == "resale":
            property_type = "buy"
            price_sgd = _parse_optional_number(raw.get("resale_price"))
            if price_sgd is None:
                msg = "HDB resale row is missing resale_price"
                raise ValueError(msg)
            rent_sgd = None
            contract_date = _parse_month_start(raw.get("month"))
            size_sqft = _parse_floor_area_sqft(raw.get("floor_area_sqm"))
            psf = _compute_psf(size_sqft=size_sqft, amount=price_sgd)
        elif source.dataset_family == "rental":
            property_type = "rent"
            price_sgd = None
            rent_sgd = _parse_optional_number(raw.get("monthly_rent"))
            if rent_sgd is None:
                msg = "HDB rental row is missing monthly_rent"
                raise ValueError(msg)
            contract_date = _parse_month_start(raw.get("rent_approval_date"))
            size_sqft = _parse_floor_area_sqft(raw.get("floor_area_sqm"))
            psf = _compute_psf(size_sqft=size_sqft, amount=rent_sgd)
        else:
            msg = f"Unsupported HDB dataset family: {source.dataset_family!r}"
            raise ValueError(msg)

        location_key = (block, street_name, town, planning_area)
        location = location_cache.get(location_key) if location_cache is not None else None
        if location is None:
            location = await self._resolve_location(
                session,
                block=block,
                street_name=street_name,
                town=town,
                planning_area=planning_area,
            )
            if location_cache is not None:
                location_cache[location_key] = location
        lat, lon, location_resolution_status = location

        lease_commence_year = _parse_lease_commence_year(lease_commence_date)
        lease_total_years = _HDB_LEASE_TOTAL_YEARS if lease_commence_year is not None else None

        return Transaction(
            project=project,
            address=address,
            size_sqft=size_sqft,
            property_type=property_type,
            price_sgd=price_sgd,
            rent_sgd=rent_sgd,
            psf=psf,
            contract_date=contract_date,
            tenure=remaining_lease,
            floor_level=storey_range,
            district=planning_area or town,
            source=source.source_name,
            source_identifier=source.source_identifier,
            source_dataset_id=source.dataset_id,
            housing_segment="hdb",
            lat=lat,
            lon=lon,
            location_resolution_status=location_resolution_status,
            hdb_town=town,
            hdb_flat_type=flat_type,
            hdb_block=block,
            hdb_street_name=street_name,
            hdb_storey_range=storey_range,
            hdb_lease_commence_date=lease_commence_date,
            hdb_remaining_lease=remaining_lease,
            hdb_flat_model=flat_model,
            lease_commence_year=lease_commence_year,
            lease_total_years=lease_total_years,
            fetched_at=datetime.now(UTC).replace(tzinfo=None),
        )

    async def collect_and_persist(
        self,
        session: AsyncSession,
        *,
        source: HdbSourceDefinition,
        rows: list[dict[str, Any]],
    ) -> HdbTransactionSyncResult:
        """Normalize and persist HDB rows with deterministic deduplication.

        Decouples external HTTP geocoding from DB write state and avoids calling
        ``session.rollback()`` when the caller owns an active transaction or pending writes.
        """
        total_fetched = len(rows)
        caller_had_transaction = _session_in_transaction(session) or _has_uncommitted_writes(
            session
        )
        existing_keys = await self._load_existing_identity_keys(session)
        # If we opened a fresh read-only transaction ourselves (no caller transaction or
        # pending ORM writes), close it cleanly before external HTTP geocoding so the
        # connection is not left idle-in-transaction.
        if not caller_had_transaction and not _has_uncommitted_writes(session):
            await session.rollback()

        resolver = PropertyResolver()
        project_resolution_cache: dict[str, int] = {}
        location_resolution_cache: dict[
            tuple[str | None, str | None, str | None, str | None],
            tuple[float | None, float | None, HdbLocationResolutionStatus],
        ] = {}

        duplicates_skipped = 0
        # Phase 1: Normalize, geocode, and deduplicate rows before starting property/insert writes.
        pending_txns: list[tuple[Transaction, str]] = []
        for raw in rows:
            try:
                txn = await self.normalize_transaction(
                    session,
                    raw=raw,
                    source=source,
                    location_cache=location_resolution_cache,
                )
            except (TypeError, ValueError) as exc:
                logger.warning("skipping_malformed_hdb_transaction", error=str(exc))
                continue

            dedup_key = _identity_key(txn)
            if dedup_key in existing_keys:
                duplicates_skipped += 1
                continue

            property_lookup = (txn.project or "").strip() or (txn.address or "").strip()
            if not property_lookup:
                logger.warning("skipping_hdb_transaction_without_identity")
                continue

            existing_keys.add(dedup_key)
            pending_txns.append((txn, property_lookup))

        # Phase 2: Resolve canonical properties and persist transactions.
        inserted = 0
        new_rows: list[dict[str, Any]] = []
        has_batch_writes = False
        for txn, property_lookup in pending_txns:
            property_id = project_resolution_cache.get(property_lookup)
            if property_id is None:
                allow_rollback_retry = (
                    not caller_had_transaction
                    and not has_batch_writes
                    and not _has_uncommitted_writes(session)
                )
                resolution = await self._resolve_property_with_retry(
                    session,
                    resolver=resolver,
                    property_lookup=property_lookup,
                    allow_rollback_retry=allow_rollback_retry,
                )
                property_id = resolution.property_id
                project_resolution_cache[property_lookup] = property_id
                has_batch_writes = True
                await promote_property_class(
                    session,
                    property_id=property_id,
                    property_class="hdb",
                )
                if txn.location_resolution_status == "block_geocoded":
                    await promote_property_coordinates(
                        session,
                        property_id=property_id,
                        lat=txn.lat,
                        lon=txn.lon,
                        coordinate_source="hdb_transaction",
                    )
                await promote_property_tenure(
                    session,
                    property_id=property_id,
                    tenure=txn.tenure,
                    lease_commence_year=txn.lease_commence_year,
                    lease_total_years=txn.lease_total_years,
                )

            new_rows.append({
                "property_id": property_id,
                "project": txn.project,
                "address": txn.address,
                "size_sqft": txn.size_sqft,
                "property_type": txn.property_type,
                "price_sgd": txn.price_sgd,
                "rent_sgd": txn.rent_sgd,
                "psf": txn.psf,
                "contract_date": txn.contract_date,
                "tenure": txn.tenure,
                "floor_level": txn.floor_level,
                "district": txn.district,
                "source": txn.source,
                "source_identifier": txn.source_identifier,
                "source_dataset_id": txn.source_dataset_id,
                "housing_segment": txn.housing_segment,
                "lat": txn.lat,
                "lon": txn.lon,
                "location_resolution_status": txn.location_resolution_status,
                "hdb_town": txn.hdb_town,
                "hdb_flat_type": txn.hdb_flat_type,
                "hdb_block": txn.hdb_block,
                "hdb_street_name": txn.hdb_street_name,
                "hdb_storey_range": txn.hdb_storey_range,
                "hdb_lease_commence_date": txn.hdb_lease_commence_date,
                "hdb_remaining_lease": txn.hdb_remaining_lease,
                "hdb_flat_model": txn.hdb_flat_model,
                "lease_commence_year": txn.lease_commence_year,
                "lease_total_years": txn.lease_total_years,
                "fetched_at": txn.fetched_at,
            })
            inserted += 1

        if new_rows:
            await session.execute(insert(Transaction), new_rows)

        return HdbTransactionSyncResult(
            inserted=inserted,
            total_fetched=total_fetched,
            duplicates_skipped=duplicates_skipped,
        )

    async def _resolve_property_with_retry(
        self,
        session: AsyncSession,
        *,
        resolver: PropertyResolver,
        property_lookup: str,
        allow_rollback_retry: bool = False,
    ) -> PropertyResolution:
        """Resolve property identity, retrying once on dropped connection only when safe.

        When the session has no caller-owned transaction or prior uncommitted writes,
        clearing the invalidated transaction via ``session.rollback()`` avoids
        ``PendingRollbackError`` on retry. When uncommitted caller/batch writes exist,
        fail visibly so the caller owns rollback and retry.
        """
        try:
            return await resolver.resolve(
                session,
                project_name=property_lookup,
                source_system="hdb",
                unresolved_status="unresolved",
            )
        except InterfaceError as exc:
            if not allow_rollback_retry:
                logger.warning(
                    "hdb_property_resolution_failed_with_uncommitted_state",
                    property_lookup=property_lookup,
                    error=str(exc),
                )
                raise
            logger.warning(
                "hdb_property_resolution_retry_after_interface_error",
                property_lookup=property_lookup,
                error=str(exc),
            )
            await session.rollback()
            return await resolver.resolve(
                session,
                project_name=property_lookup,
                source_system="hdb",
                unresolved_status="unresolved",
            )

    async def _resolve_location(
        self,
        session: AsyncSession,
        *,
        block: str | None,
        street_name: str | None,
        town: str | None,
        planning_area: str | None,
    ) -> tuple[float | None, float | None, HdbLocationResolutionStatus]:
        if block and street_name:
            block_address = f"{block} {street_name}, Singapore"
            diagnostics = await self._geocoding.resolve_with_diagnostics(
                session,
                project=None,
                address=block_address,
            )
            if diagnostics.result is not None:
                return (
                    diagnostics.result.lat,
                    diagnostics.result.lon,
                    "block_geocoded",
                )

        centroid = resolve_hdb_town_centroid(town=town, planning_area=planning_area)
        if centroid is not None:
            return (centroid[0], centroid[1], "town_fallback")

        return (None, None, "unresolved")

    async def _load_existing_identity_keys(self, session: AsyncSession) -> set[tuple[object, ...]]:
        stmt = select(
            Transaction.source_dataset_id,
            Transaction.contract_date,
            Transaction.property_type,
            Transaction.hdb_block,
            Transaction.hdb_street_name,
            Transaction.hdb_flat_type,
            Transaction.hdb_storey_range,
            Transaction.size_sqft,
            Transaction.price_sgd,
            Transaction.rent_sgd,
        ).where(Transaction.housing_segment == "hdb")

        keys: set[tuple[object, ...]] = set()
        for row in (await session.execute(stmt)).all():
            if row.property_type == "buy":
                keys.add((
                    row.source_dataset_id,
                    row.contract_date,
                    row.hdb_block,
                    row.hdb_street_name,
                    row.hdb_flat_type,
                    row.hdb_storey_range,
                    row.size_sqft,
                    row.price_sgd,
                ))
            else:
                keys.add((
                    row.source_dataset_id,
                    row.contract_date,
                    row.hdb_block,
                    row.hdb_street_name,
                    row.hdb_flat_type,
                    row.rent_sgd,
                ))
        return keys


def _session_in_transaction(session: AsyncSession) -> bool:
    checker = getattr(session, "in_transaction", None)
    return bool(checker()) if callable(checker) else False


def _has_uncommitted_writes(session: AsyncSession) -> bool:
    return bool(
        getattr(session, "new", None)
        or getattr(session, "dirty", None)
        or getattr(session, "deleted", None)
    )


def resolve_hdb_town_centroid(
    *,
    town: str | None,
    planning_area: str | None = None,
) -> tuple[float, float] | None:
    """Return deterministic centroid for town/planning area, when configured."""
    for candidate in (town, planning_area):
        key = _normalize_town_key(candidate)
        if key is None:
            continue
        mapped_key = _TOWN_ALIASES.get(key, key)
        centroid = HDB_TOWN_CENTROIDS.get(mapped_key)
        if centroid is not None:
            return centroid
    return None


def _identity_key(txn: Transaction) -> tuple[object, ...]:
    if txn.property_type == "buy":
        return (
            txn.source_dataset_id,
            txn.contract_date,
            txn.hdb_block,
            txn.hdb_street_name,
            txn.hdb_flat_type,
            txn.hdb_storey_range,
            txn.size_sqft,
            txn.price_sgd,
        )
    return (
        txn.source_dataset_id,
        txn.contract_date,
        txn.hdb_block,
        txn.hdb_street_name,
        txn.hdb_flat_type,
        txn.rent_sgd,
    )


def _build_project_label(*, block: str | None, street_name: str | None, town: str | None) -> str:
    if block and street_name:
        return f"{block} {street_name}".strip()
    if town:
        return f"{town} HDB"
    return "HDB"


def _build_address(*, block: str | None, street_name: str | None, town: str | None) -> str:
    parts = [part for part in (block, street_name, town, "Singapore") if part]
    return ", ".join(parts)


def _normalize_town_key(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.upper().replace("-", " ").strip().split())
    normalized = normalized.replace(" / ", "/")
    return normalized or None


def _clean_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in {"-", "N/A", "NA"}:
        return None
    return " ".join(text.split())


def _parse_optional_number(value: object) -> float | None:
    text = _clean_text(value)
    if text is None:
        return None
    cleaned = text.replace(",", "").replace("$", "")
    try:
        return float(cleaned)
    except ValueError:
        return None


def _parse_floor_area_sqft(value: object) -> float | None:
    sqm = _parse_optional_number(value)
    if sqm is None:
        return None
    return sqm * _SQM_TO_SQFT


def _parse_month_start(value: object) -> datetime | None:
    text = _clean_text(value)
    if text is None:
        return None

    match = _MONTH_PATTERN.match(text)
    if match is None:
        return None

    year = int(match.group("year"))
    month = int(match.group("month"))
    return datetime(year, month, 1).replace(tzinfo=None)


def _parse_lease_commence_year(lease_commence_date: str | None) -> int | None:
    """Parse HDB lease commencement year from a year string like ``"2005"``."""
    if lease_commence_date is None:
        return None
    try:
        return int(lease_commence_date)
    except ValueError:
        return None


def _compute_psf(*, size_sqft: float | None, amount: float | None) -> float | None:
    if size_sqft is None or size_sqft <= 0:
        return None
    if amount is None or amount <= 0:
        return None
    return amount / size_sqft
