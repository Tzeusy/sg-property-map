"""Canonical property resolution and shortlist seeding."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from main.config.shortlist import Development, DevelopmentRegistry, load_registry
from main.models.property import Property
from main.models.property_alias import PropertyAlias
from main.services.property_coordinate_overrides import (
    load_property_coordinate_overrides,
    resolve_property_coordinate_override,
)

ResolutionMatch = Literal[
    "created",
    "exact_alias",
    "exact_canonical",
    "fuzzy",
    "shortlist",
]
FallbackStatus = Literal["inferred", "unresolved"]

_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")
_FUZZY_THRESHOLD = 93.0
_FUZZY_MARGIN = 3.0
_FUZZY_CANDIDATE_LIMIT = 64
_EXACT_ONLY_SOURCES = frozenset({"hdb"})


def normalize_property_name(name: str) -> str:
    text = _NORMALIZE_RE.sub(" ", name.strip().lower())
    return " ".join(text.split())


@dataclass(frozen=True)
class PropertyResolution:
    property_id: int
    matched_by: ResolutionMatch
    created: bool
    resolution_status: str


@dataclass(frozen=True)
class ShortlistSeedResult:
    properties_created: int = 0
    properties_updated: int = 0
    aliases_created: int = 0


class PropertyResolver:
    def __init__(
        self,
        registry: DevelopmentRegistry | None = None,
        *,
        fuzzy_threshold: float = _FUZZY_THRESHOLD,
        fuzzy_margin: float = _FUZZY_MARGIN,
        fuzzy_candidate_limit: int = _FUZZY_CANDIDATE_LIMIT,
    ) -> None:
        self._registry = registry
        self._fuzzy_threshold = fuzzy_threshold
        self._fuzzy_margin = fuzzy_margin
        self._fuzzy_candidate_limit = max(2, fuzzy_candidate_limit)

    @property
    def registry(self) -> DevelopmentRegistry:
        if self._registry is None:
            self._registry = load_registry()
        return self._registry

    async def resolve(
        self,
        session: AsyncSession,
        *,
        project_name: str,
        source_system: str,
        unresolved_status: FallbackStatus = "unresolved",
    ) -> PropertyResolution:
        normalized_key = normalize_property_name(project_name)
        if not normalized_key:
            raise ValueError("project_name must contain at least one alphanumeric character")

        exact_alias = await session.scalar(
            select(PropertyAlias).where(PropertyAlias.normalized_alias_key == normalized_key)
        )
        if exact_alias is not None:
            property_row = await session.get(Property, exact_alias.property_id)
            assert property_row is not None
            await _apply_property_coordinate_override(session, property_row)
            return PropertyResolution(
                property_id=exact_alias.property_id,
                matched_by="exact_alias",
                created=False,
                resolution_status=property_row.resolution_status,
            )

        exact_property = await session.scalar(
            select(Property).where(Property.normalized_name_key == normalized_key)
        )
        if exact_property is not None:
            await _apply_property_coordinate_override(session, exact_property)
            return PropertyResolution(
                property_id=exact_property.id,
                matched_by="exact_canonical",
                created=False,
                resolution_status=exact_property.resolution_status,
            )

        shortlist_match = self._lookup_shortlist_exact(normalized_key)
        if shortlist_match is not None:
            property_row, created, _, _ = await _upsert_shortlist_property(
                session,
                shortlist_match,
            )
            await _apply_property_coordinate_override(session, property_row)
            return PropertyResolution(
                property_id=property_row.id,
                matched_by="shortlist",
                created=created,
                resolution_status=property_row.resolution_status,
            )

        # HDB names are official block addresses, so a near match is a different block.
        fuzzy_match = (
            None
            if source_system in _EXACT_ONLY_SOURCES
            else await self._find_fuzzy_match(session, normalized_key)
        )
        if fuzzy_match is not None:
            await _ensure_property_alias(
                session,
                property_row=fuzzy_match,
                alias=project_name,
                source_system=source_system,
            )
            await _apply_property_coordinate_override(session, fuzzy_match)
            return PropertyResolution(
                property_id=fuzzy_match.id,
                matched_by="fuzzy",
                created=False,
                resolution_status=fuzzy_match.resolution_status,
            )

        created_property = await _create_fallback_property(
            session,
            project_name=project_name,
            source_system=source_system,
            resolution_status=unresolved_status,
        )
        await _apply_property_coordinate_override(session, created_property)
        return PropertyResolution(
            property_id=created_property.id,
            matched_by="created",
            created=True,
            resolution_status=created_property.resolution_status,
        )

    async def _find_fuzzy_match(
        self,
        session: AsyncSession,
        normalized_key: str,
    ) -> Property | None:
        candidate_ids = await self._find_fuzzy_candidate_ids(session, normalized_key)
        if not candidate_ids:
            return None

        properties = (
            await session.execute(
                select(Property)
                .options(selectinload(Property.aliases))
                .where(Property.id.in_(candidate_ids))
                .order_by(Property.id)
            )
        ).scalars().all()
        best_property: Property | None = None
        best_score = 0.0
        second_best = 0.0

        for property_row in properties:
            score = fuzz.ratio(normalized_key, property_row.normalized_name_key)
            for alias in property_row.aliases:
                score = max(score, fuzz.ratio(normalized_key, alias.normalized_alias_key))

            if score > best_score:
                second_best = best_score
                best_score = score
                best_property = property_row
            elif score > second_best:
                second_best = score

        if best_property is None or best_score < self._fuzzy_threshold:
            return None
        if second_best and best_score - second_best < self._fuzzy_margin:
            return None
        return best_property

    async def _find_fuzzy_candidate_ids(
        self,
        session: AsyncSession,
        normalized_key: str,
    ) -> list[int]:
        canonical_similarity = func.similarity(
            Property.normalized_name_key,
            normalized_key,
        )
        alias_similarity = func.similarity(
            PropertyAlias.normalized_alias_key,
            normalized_key,
        )

        canonical_candidates = (
            select(
                Property.id.label("property_id"),
                canonical_similarity.label("trigram_score"),
            )
            .where(Property.normalized_name_key.op("%")(normalized_key))
            .order_by(canonical_similarity.desc(), Property.id.asc())
            .limit(self._fuzzy_candidate_limit)
        )
        alias_candidates = (
            select(
                PropertyAlias.property_id.label("property_id"),
                alias_similarity.label("trigram_score"),
            )
            .where(PropertyAlias.normalized_alias_key.op("%")(normalized_key))
            .order_by(alias_similarity.desc(), PropertyAlias.property_id.asc())
            .limit(self._fuzzy_candidate_limit)
        )
        fuzzy_candidates = canonical_candidates.union_all(alias_candidates).subquery()

        return list(
            (
                await session.execute(
                    select(fuzzy_candidates.c.property_id)
                    .group_by(fuzzy_candidates.c.property_id)
                    .order_by(
                        func.max(fuzzy_candidates.c.trigram_score).desc(),
                        fuzzy_candidates.c.property_id.asc(),
                    )
                    .limit(self._fuzzy_candidate_limit)
                )
            ).scalars()
        )

    def _lookup_shortlist_exact(self, normalized_key: str) -> Development | None:
        for development in self.registry.developments:
            if normalize_property_name(development.canonical) == normalized_key:
                return development
            for alias in development.aliases:
                if normalize_property_name(alias) == normalized_key:
                    return development
        return None


async def seed_shortlist_properties(
    session: AsyncSession,
    *,
    registry: DevelopmentRegistry | None = None,
) -> ShortlistSeedResult:
    active_registry = registry or load_registry()

    properties_created = 0
    properties_updated = 0
    aliases_created = 0

    for development in active_registry.developments:
        _, created, updated, new_aliases = await _upsert_shortlist_property(
            session,
            development,
        )
        properties_created += int(created)
        properties_updated += int(updated)
        aliases_created += new_aliases

    return ShortlistSeedResult(
        properties_created=properties_created,
        properties_updated=properties_updated,
        aliases_created=aliases_created,
    )


async def apply_property_coordinate_overrides(
    session: AsyncSession,
    *,
    property_ids: set[int] | None = None,
) -> int:
    """Apply configured coordinate overrides to canonical properties.

    Returns the number of rows updated.
    """
    overrides = load_property_coordinate_overrides()
    if not overrides:
        return 0

    stmt = select(Property).where(Property.normalized_name_key.in_(tuple(overrides.keys())))
    if property_ids:
        stmt = stmt.where(Property.id.in_(property_ids))

    updated = 0
    properties = list((await session.execute(stmt)).scalars().all())
    for property_row in properties:
        override = overrides.get(property_row.normalized_name_key)
        if override is None:
            continue
        changed = await _set_property_coordinates(
            session,
            property_row=property_row,
            lat=override[0],
            lon=override[1],
            coordinate_source="override",
        )
        updated += int(changed)

    return updated


def _shortlist_lookup_keys(development: Development) -> list[str]:
    keys = [normalize_property_name(development.canonical)]
    for alias in development.aliases:
        normalized = normalize_property_name(alias)
        if normalized and normalized not in keys:
            keys.append(normalized)
    return keys


async def _apply_property_coordinate_override(
    session: AsyncSession,
    property_row: Property,
) -> bool:
    override = resolve_property_coordinate_override(
        property_row.canonical_name,
        normalized_name_key=property_row.normalized_name_key,
    )
    if override is None:
        return False

    return await _set_property_coordinates(
        session,
        property_row=property_row,
        lat=override[0],
        lon=override[1],
        coordinate_source="override",
    )


async def _set_property_coordinates(
    session: AsyncSession,
    *,
    property_row: Property,
    lat: float,
    lon: float,
    coordinate_source: str,
) -> bool:
    changed = False
    if property_row.lat != lat:
        property_row.lat = lat
        changed = True
    if property_row.lon != lon:
        property_row.lon = lon
        changed = True
    if property_row.coordinate_source != coordinate_source:
        property_row.coordinate_source = coordinate_source
        changed = True
    if property_row.geocode_status != "resolved":
        property_row.geocode_status = "resolved"
        changed = True
    if property_row.geocode_onemap_failures != 0:
        property_row.geocode_onemap_failures = 0
        changed = True
    if property_row.geocode_nominatim_failures != 0:
        property_row.geocode_nominatim_failures = 0
        changed = True
    if property_row.geocode_next_attempt_at is not None:
        property_row.geocode_next_attempt_at = None
        changed = True

    if changed:
        await session.flush()
    return changed


async def _find_shortlist_property(
    session: AsyncSession,
    development: Development,
) -> Property | None:
    lookup_keys = _shortlist_lookup_keys(development)
    canonical_key = lookup_keys[0]

    property_row = await session.scalar(
        select(Property).where(Property.normalized_name_key == canonical_key)
    )
    if property_row is not None:
        return property_row

    alias_row = await session.scalar(
        select(PropertyAlias)
        .where(PropertyAlias.normalized_alias_key.in_(lookup_keys))
        .order_by(PropertyAlias.id)
    )
    if alias_row is None:
        return None
    return await session.get(Property, alias_row.property_id)


async def _upsert_shortlist_property(
    session: AsyncSession,
    development: Development,
) -> tuple[Property, bool, bool, int]:
    normalized_name_key = normalize_property_name(development.canonical)
    property_row = await _find_shortlist_property(session, development)
    created = False
    updated = False

    coordinate_source = (
        "registry"
        if development.lat is not None and development.lon is not None
        else None
    )

    if property_row is None:
        property_row = Property(
            canonical_name=development.canonical.strip(),
            normalized_name_key=normalized_name_key,
            address=development.address,
            district=development.district,
            lat=development.lat,
            lon=development.lon,
            resolution_status="verified",
            coordinate_source=coordinate_source,
            primary_source="shortlist",
            geocode_status="resolved" if coordinate_source else "pending",
        )
        session.add(property_row)
        await session.flush()
        created = True
    else:
        if property_row.canonical_name != development.canonical.strip():
            property_row.canonical_name = development.canonical.strip()
            updated = True
        if property_row.normalized_name_key != normalized_name_key:
            property_row.normalized_name_key = normalized_name_key
            updated = True
        if property_row.address != development.address:
            property_row.address = development.address
            updated = True
        if property_row.district != development.district:
            property_row.district = development.district
            updated = True
        if property_row.lat != development.lat:
            property_row.lat = development.lat
            updated = True
        if property_row.lon != development.lon:
            property_row.lon = development.lon
            updated = True
        if property_row.resolution_status != "verified":
            property_row.resolution_status = "verified"
            updated = True
        if property_row.coordinate_source != coordinate_source:
            property_row.coordinate_source = coordinate_source
            updated = True
        if property_row.primary_source != "shortlist":
            property_row.primary_source = "shortlist"
            updated = True
        target_geocode_status = "resolved" if coordinate_source else "pending"
        if property_row.geocode_status != target_geocode_status:
            property_row.geocode_status = target_geocode_status
            updated = True
        if property_row.geocode_onemap_failures != 0:
            property_row.geocode_onemap_failures = 0
            updated = True
        if property_row.geocode_nominatim_failures != 0:
            property_row.geocode_nominatim_failures = 0
            updated = True
        if property_row.geocode_next_attempt_at is not None:
            property_row.geocode_next_attempt_at = None
            updated = True

    aliases_created = 0
    for alias in development.aliases:
        aliases_created += int(
            await _ensure_property_alias(
                session,
                property_row=property_row,
                alias=alias,
                source_system="shortlist",
            )
        )

    updated = (await _apply_property_coordinate_override(session, property_row)) or updated
    return property_row, created, updated, aliases_created


async def promote_property_class(
    session: AsyncSession,
    *,
    property_id: int | None,
    property_class: str,
) -> bool:
    """Populate canonical property class when it is currently missing.

    Returns ``True`` when the property row is updated, otherwise ``False``.
    Existing property_class values are preserved (first-writer wins).
    """
    if property_id is None or not property_class:
        return False

    property_row = await session.get(Property, property_id)
    if property_row is None:
        return False

    if property_row.property_class is not None:
        return False

    property_row.property_class = property_class
    return True


async def promote_property_tenure(
    session: AsyncSession,
    *,
    property_id: int | None,
    tenure: str | None,
    lease_commence_year: int | None,
    lease_total_years: int | None,
) -> bool:
    """Populate canonical property tenure when it is currently missing.

    Returns ``True`` when the property row is updated, otherwise ``False``.
    Existing tenure values are preserved (first-writer wins).
    """
    if property_id is None or not tenure:
        return False

    property_row = await session.get(Property, property_id)
    if property_row is None:
        return False

    if property_row.tenure is not None:
        return False

    property_row.tenure = tenure
    property_row.lease_commence_year = lease_commence_year
    property_row.lease_total_years = lease_total_years
    return True


async def promote_property_coordinates(
    session: AsyncSession,
    *,
    property_id: int | None,
    lat: float | None,
    lon: float | None,
    coordinate_source: str,
    replace: bool = False,
) -> bool:
    """Populate canonical property coordinates when they are currently missing.

    Returns ``True`` when the property row is updated, otherwise ``False``.
    Existing canonical coordinates are preserved unless ``replace`` is set, which is for
    sources that publish a position themselves. Configured overrides always win.
    """
    if property_id is None or lat is None or lon is None:
        return False

    property_row = await session.get(Property, property_id)
    if property_row is None:
        return False

    override_applied = await _apply_property_coordinate_override(session, property_row)
    if override_applied:
        return True

    if not replace and property_row.lat is not None and property_row.lon is not None:
        return False

    return await _set_property_coordinates(
        session,
        property_row=property_row,
        lat=lat,
        lon=lon,
        coordinate_source=coordinate_source,
    )


async def _create_fallback_property(
    session: AsyncSession,
    *,
    project_name: str,
    source_system: str,
    resolution_status: FallbackStatus,
) -> Property:
    property_row = Property(
        canonical_name=project_name.strip(),
        normalized_name_key=normalize_property_name(project_name),
        resolution_status=resolution_status,
        primary_source=source_system,
        geocode_status="pending",
    )
    session.add(property_row)
    await session.flush()
    await _ensure_property_alias(
        session,
        property_row=property_row,
        alias=project_name,
        source_system=source_system,
    )
    return property_row


async def _ensure_property_alias(
    session: AsyncSession,
    *,
    property_row: Property,
    alias: str,
    source_system: str,
) -> bool:
    normalized_alias_key = normalize_property_name(alias)
    if not normalized_alias_key:
        return False

    existing = await session.scalar(
        select(PropertyAlias).where(PropertyAlias.normalized_alias_key == normalized_alias_key)
    )
    if existing is not None:
        return False

    session.add(
        PropertyAlias(
            property_id=property_row.id,
            alias=alias.strip(),
            normalized_alias_key=normalized_alias_key,
            source_system=source_system,
        )
    )
    await session.flush()
    return True
