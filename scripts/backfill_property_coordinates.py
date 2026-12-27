"""CLI entrypoint for canonical property coordinate backfill."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, func, or_, select

from main.config.logging import setup_logging
from main.db.init import init_db
from main.db.session import _get_session_factory
from main.models.listing import Listing
from main.models.property import Property
from main.services.geocoding import (
    GeocodeResolutionDiagnostics,
    GeocodingService,
    create_geocoding_service,
)
from main.services.property_resolver import (
    apply_property_coordinate_overrides,
    promote_property_coordinates,
)

setup_logging()

_GEOCODE_STATUS_PENDING = "pending"
_GEOCODE_STATUS_COOLDOWN = "cooldown"
_GEOCODE_STATUS_RESOLVED = "resolved"
_PROPERTY_FAILURE_THRESHOLD = 2
_PROPERTY_COOLDOWN_HOURS = 24


@dataclass
class PropertyCoordinateBackfillStats:
    properties_scanned: int = 0
    properties_updated: int = 0
    properties_overridden: int = 0
    properties_skipped: int = 0
    properties_promoted_from_listings: int = 0
    properties_geocoded: int = 0
    geocode_failures: int = 0
    batches_processed: int = 0


@dataclass(frozen=True)
class _PropertyGeocodeSnapshot:
    id: int
    canonical_name: str
    address: str | None
    geocode_status: str


@dataclass(frozen=True)
class _PropertyGeocodeOutcome:
    diagnostics: GeocodeResolutionDiagnostics
    attempted_at: datetime


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill missing canonical property coordinates in bounded batches, "
            "promoting from linked listings first and falling back to geocoding."
        ),
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Maximum properties to process per batch (default: 100).",
    )
    parser.add_argument(
        "--max-batches",
        type=int,
        default=None,
        help="Optional cap on batches to process in this run.",
    )
    parser.add_argument(
        "--single-transaction",
        dest="commit_per_batch",
        action="store_false",
        help=(
            "Commit once at the end of the run instead of after each batch. "
            "Default behavior commits per batch."
        ),
    )
    parser.add_argument(
        "--skip-geocoding",
        action="store_true",
        help=(
            "Only promote coordinates from linked listings or registry/cache hits; "
            "do not attempt external geocoding fallback."
        ),
    )
    parser.set_defaults(commit_per_batch=True)
    return parser.parse_args(argv)


async def backfill_property_coordinates(
    session,
    *,
    geocoding: GeocodingService,
    batch_size: int = 100,
    max_batches: int | None = None,
    commit_per_batch: bool = True,
    skip_geocoding: bool = False,
) -> PropertyCoordinateBackfillStats:
    if batch_size <= 0:
        raise ValueError("batch_size must be > 0")
    if max_batches is not None and max_batches <= 0:
        raise ValueError("max_batches must be > 0 when provided")

    stats = PropertyCoordinateBackfillStats()
    overridden = await apply_property_coordinate_overrides(session)
    stats.properties_overridden += overridden
    stats.properties_updated += overridden
    processed_property_ids: set[int] = set()
    processed_pending_in_run = False

    while True:
        if max_batches is not None and stats.batches_processed >= max_batches:
            break

        batch = await _load_property_batch(
            session,
            batch_size=batch_size,
            exclude_property_ids=processed_property_ids,
            include_cooldown=False,
        )
        if not batch and processed_pending_in_run:
            break
        if not batch and not processed_pending_in_run:
            batch = await _load_property_batch(
                session,
                batch_size=batch_size,
                exclude_property_ids=processed_property_ids,
                include_cooldown=True,
            )
        if not batch:
            break

        snapshots = [
            _PropertyGeocodeSnapshot(
                id=property_row.id,
                canonical_name=property_row.canonical_name,
                address=property_row.address,
                geocode_status=property_row.geocode_status,
            )
            for property_row in batch
        ]

        processed_property_ids.update(property_row.id for property_row in snapshots)
        if any(
            property_row.geocode_status == _GEOCODE_STATUS_PENDING
            for property_row in snapshots
        ):
            processed_pending_in_run = True
        stats.properties_scanned += len(snapshots)
        listing_coordinates = await _load_batch_listing_coordinates(
            session,
            property_ids=[property_row.id for property_row in snapshots],
        )
        await session.commit()

        unresolved = [
            property_row
            for property_row in snapshots
            if property_row.id not in listing_coordinates
        ]
        geocode_outcomes: dict[int, _PropertyGeocodeOutcome] = {}

        for property_row in unresolved:
            if skip_geocoding:
                stats.properties_skipped += 1
                continue

            diagnostics = await geocoding.resolve_with_diagnostics(
                session,
                property_row.canonical_name,
                property_row.address,
            )
            geocode_outcomes[property_row.id] = _PropertyGeocodeOutcome(
                diagnostics=diagnostics,
                attempted_at=_utcnow(),
            )

        property_rows = {
            property_row.id: property_row
            for property_row in await _load_properties_by_id(
                session,
                property_ids=[property_row.id for property_row in snapshots],
            )
        }

        for property_row in snapshots:
            coordinates = listing_coordinates.get(property_row.id)
            if coordinates is None:
                continue
            updated = await promote_property_coordinates(
                session,
                property_id=property_row.id,
                lat=coordinates[0],
                lon=coordinates[1],
                coordinate_source="listing",
            )
            stats.properties_promoted_from_listings += int(updated)
            stats.properties_updated += int(updated)

        for property_row in unresolved:
            if skip_geocoding:
                continue

            current_row = property_rows[property_row.id]
            outcome = geocode_outcomes[property_row.id]
            diagnostics = outcome.diagnostics
            attempted_at = outcome.attempted_at

            if (
                diagnostics.onemap_attempted
                or diagnostics.nominatim_attempted
                or diagnostics.result is not None
            ):
                current_row.geocode_last_attempted_at = attempted_at

            if diagnostics.onemap_attempted and not diagnostics.onemap_succeeded:
                current_row.geocode_onemap_failures += 1
            if diagnostics.nominatim_attempted and not diagnostics.nominatim_succeeded:
                current_row.geocode_nominatim_failures += 1

            if diagnostics.result is None:
                if _should_enter_cooldown(current_row):
                    current_row.geocode_status = _GEOCODE_STATUS_COOLDOWN
                    current_row.geocode_next_attempt_at = attempted_at + timedelta(
                        hours=_PROPERTY_COOLDOWN_HOURS
                    )
                stats.properties_skipped += 1
                if diagnostics.onemap_attempted or diagnostics.nominatim_attempted:
                    stats.geocode_failures += 1
                continue

            updated = await promote_property_coordinates(
                session,
                property_id=property_row.id,
                lat=diagnostics.result.lat,
                lon=diagnostics.result.lon,
                coordinate_source="geocoder",
            )
            if updated:
                current_row.geocode_last_attempted_at = attempted_at
                stats.properties_updated += 1
                stats.properties_geocoded += 1
            else:
                stats.properties_skipped += 1

        await session.flush()
        if commit_per_batch:
            await session.commit()
        stats.batches_processed += 1

    return stats


async def _load_property_batch(
    session,
    *,
    batch_size: int,
    exclude_property_ids: set[int],
    include_cooldown: bool,
) -> list[Property]:
    now = _utcnow()
    queue_rank = case(
        (Property.geocode_status == _GEOCODE_STATUS_PENDING, 0),
        else_=1,
    )
    status_filter = (
        or_(
            Property.geocode_status == _GEOCODE_STATUS_PENDING,
            and_(
                Property.geocode_status == _GEOCODE_STATUS_COOLDOWN,
                Property.geocode_next_attempt_at.is_not(None),
                Property.geocode_next_attempt_at <= now,
            ),
        )
        if include_cooldown
        else (Property.geocode_status == _GEOCODE_STATUS_PENDING)
    )
    stmt = (
        select(Property)
        .where(((Property.lat.is_(None)) | (Property.lon.is_(None))), status_filter)
        .order_by(
            queue_rank.asc(),
            Property.geocode_next_attempt_at.asc().nullsfirst(),
            Property.id.asc(),
        )
        .limit(batch_size)
    )
    if exclude_property_ids:
        stmt = stmt.where(Property.id.not_in(exclude_property_ids))
    return list((await session.execute(stmt)).scalars().all())


async def _load_batch_listing_coordinates(
    session,
    *,
    property_ids: list[int],
) -> dict[int, tuple[float, float]]:
    if not property_ids:
        return {}

    sample_count = func.count(Listing.id)
    first_listing_id = func.min(Listing.id)
    coords_stmt = (
        select(
            Listing.property_id,
            Listing.lat,
            Listing.lon,
            sample_count.label("sample_count"),
            first_listing_id.label("first_listing_id"),
        )
        .where(
            Listing.property_id.in_(property_ids),
            Listing.lat.is_not(None),
            Listing.lon.is_not(None),
        )
        .group_by(Listing.property_id, Listing.lat, Listing.lon)
        .order_by(
            Listing.property_id.asc(),
            sample_count.desc(),
            first_listing_id.asc(),
            Listing.lat.asc(),
            Listing.lon.asc(),
        )
    )
    coordinate_rows = (await session.execute(coords_stmt)).all()

    best_coordinates: dict[int, tuple[float, float]] = {}
    for property_id, lat, lon, _sample_count, _first_listing_id in coordinate_rows:
        if property_id is None or property_id in best_coordinates:
            continue
        if lat is None or lon is None:
            continue
        best_coordinates[property_id] = (float(lat), float(lon))

    return best_coordinates


async def _load_properties_by_id(
    session,
    *,
    property_ids: list[int],
) -> list[Property]:
    if not property_ids:
        return []

    stmt = select(Property).where(Property.id.in_(property_ids)).order_by(Property.id.asc())
    return list((await session.execute(stmt)).scalars().all())


def _should_enter_cooldown(property_row: Property) -> bool:
    return (
        property_row.geocode_onemap_failures > _PROPERTY_FAILURE_THRESHOLD
        and property_row.geocode_nominatim_failures > _PROPERTY_FAILURE_THRESHOLD
    )


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


async def _run(args: argparse.Namespace) -> int:
    factory = _get_session_factory()
    await init_db(factory.kw["bind"])

    geocoding = create_geocoding_service()
    try:
        async with factory() as session:
            stats = await backfill_property_coordinates(
                session,
                geocoding=geocoding,
                batch_size=args.batch_size,
                max_batches=args.max_batches,
                commit_per_batch=args.commit_per_batch,
                skip_geocoding=args.skip_geocoding,
            )
            if not args.commit_per_batch:
                await session.commit()
    finally:
        await geocoding.close()

    print(
        "Property coordinate backfill complete: "
        f"properties_scanned={stats.properties_scanned} "
        f"properties_updated={stats.properties_updated} "
        f"properties_overridden={stats.properties_overridden} "
        f"properties_skipped={stats.properties_skipped} "
        f"properties_promoted_from_listings={stats.properties_promoted_from_listings} "
        f"properties_geocoded={stats.properties_geocoded} "
        f"geocode_failures={stats.geocode_failures} "
        f"batches_processed={stats.batches_processed}"
    )
    return 0


def main() -> None:
    args = _parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
