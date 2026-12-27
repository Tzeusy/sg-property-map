from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.config.shortlist import Development, DevelopmentRegistry
from main.models.property import Property
from main.models.property_alias import PropertyAlias
from main.services import property_resolver as property_resolver_module
from main.services.property_resolver import (
    PropertyResolver,
    apply_property_coordinate_overrides,
    promote_property_tenure,
    seed_shortlist_properties,
)


async def test_resolve_matches_exact_alias(db_session: AsyncSession) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()
    db_session.add(
        PropertyAlias(
            property_id=property_row.id,
            alias="ONE SHENTON WAY",
            normalized_alias_key="one shenton way",
            source_system="shortlist",
        )
    )
    await db_session.flush()

    resolver = PropertyResolver()
    result = await resolver.resolve(
        db_session,
        project_name="one shenton way",
        source_system="ura",
    )

    assert result.property_id == property_row.id
    assert result.matched_by == "exact_alias"
    assert result.created is False


async def test_resolve_exact_alias_bypasses_fuzzy_lookup(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()
    db_session.add(
        PropertyAlias(
            property_id=property_row.id,
            alias="ONE SHENTON WAY",
            normalized_alias_key="one shenton way",
            source_system="shortlist",
        )
    )
    await db_session.flush()

    resolver = PropertyResolver()

    async def _fail_fuzzy(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("fuzzy lookup should not run for exact alias matches")

    monkeypatch.setattr(resolver, "_find_fuzzy_match", _fail_fuzzy)

    result = await resolver.resolve(
        db_session,
        project_name="one shenton way",
        source_system="ura",
    )

    assert result.property_id == property_row.id
    assert result.matched_by == "exact_alias"


async def test_resolve_matches_exact_canonical_name(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="One Bernam",
        normalized_name_key="one bernam",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()

    resolver = PropertyResolver()
    result = await resolver.resolve(
        db_session,
        project_name=" one bernam ",
        source_system="ura",
    )

    assert result.property_id == property_row.id
    assert result.matched_by == "exact_canonical"
    assert result.created is False


async def test_resolve_exact_canonical_bypasses_fuzzy_lookup(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    property_row = Property(
        canonical_name="One Bernam",
        normalized_name_key="one bernam",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()

    resolver = PropertyResolver()

    async def _fail_fuzzy(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("fuzzy lookup should not run for exact canonical matches")

    monkeypatch.setattr(resolver, "_find_fuzzy_match", _fail_fuzzy)

    result = await resolver.resolve(
        db_session,
        project_name=" one bernam ",
        source_system="ura",
    )

    assert result.property_id == property_row.id
    assert result.matched_by == "exact_canonical"


async def test_resolve_uses_shortlist_registry_when_db_is_empty(
    db_session: AsyncSession,
) -> None:
    registry = DevelopmentRegistry(
        [
            Development(
                canonical="V on Shenton",
                aliases=["VOS"],
                lat=1.2777,
                lon=103.8496,
                district=1,
            )
        ]
    )
    resolver = PropertyResolver(registry=registry)

    result = await resolver.resolve(
        db_session,
        project_name="vos",
        source_system="portal",
    )

    created = await db_session.get(Property, result.property_id)
    assert created is not None
    assert created.canonical_name == "V on Shenton"
    assert created.resolution_status == "verified"
    assert created.coordinate_source == "registry"
    assert created.primary_source == "shortlist"
    assert result.matched_by == "shortlist"
    assert result.created is True


async def test_resolve_shortlist_match_bypasses_fuzzy_lookup(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = DevelopmentRegistry(
        [
            Development(
                canonical="V on Shenton",
                aliases=["VOS"],
                lat=1.2777,
                lon=103.8496,
                district=1,
            )
        ]
    )
    resolver = PropertyResolver(registry=registry)

    async def _fail_fuzzy(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("fuzzy lookup should not run for shortlist matches")

    monkeypatch.setattr(resolver, "_find_fuzzy_match", _fail_fuzzy)

    result = await resolver.resolve(
        db_session,
        project_name="vos",
        source_system="portal",
    )

    assert result.matched_by == "shortlist"
    assert result.created is True


async def test_seed_shortlist_properties_is_idempotent(
    db_session: AsyncSession,
) -> None:
    registry = DevelopmentRegistry(
        [
            Development(
                canonical="One Shenton",
                aliases=["1 Shenton", "ONE SHENTON"],
                lat=1.2793,
                lon=103.8506,
                district=1,
            ),
            Development(
                canonical="Marina One Residences",
                aliases=["Marina One"],
                lat=1.2767,
                lon=103.8533,
                district=1,
            ),
        ]
    )

    first = await seed_shortlist_properties(db_session, registry=registry)
    second = await seed_shortlist_properties(db_session, registry=registry)

    property_count = await db_session.scalar(select(func.count()).select_from(Property))
    alias_count = await db_session.scalar(select(func.count()).select_from(PropertyAlias))
    seeded = (
        await db_session.execute(
            select(Property).order_by(Property.canonical_name)
        )
    ).scalars().all()

    assert first.properties_created == 2
    assert first.aliases_created == 3
    assert second.properties_created == 0
    assert second.aliases_created == 0
    assert property_count == 2
    assert alias_count == 3
    assert [row.canonical_name for row in seeded] == [
        "Marina One Residences",
        "One Shenton",
    ]
    assert all(row.resolution_status == "verified" for row in seeded)
    assert all(row.primary_source == "shortlist" for row in seeded)


async def test_seed_shortlist_promotes_existing_alias_backed_property(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="VOS",
        normalized_name_key="vos",
        resolution_status="unresolved",
        primary_source="portal",
    )
    db_session.add(property_row)
    await db_session.flush()
    db_session.add(
        PropertyAlias(
            property_id=property_row.id,
            alias="VOS",
            normalized_alias_key="vos",
            source_system="portal",
        )
    )
    await db_session.flush()

    registry = DevelopmentRegistry(
        [
            Development(
                canonical="V on Shenton",
                aliases=["VOS"],
                address="5 Shenton Way",
                lat=1.2777,
                lon=103.8496,
                district=1,
            )
        ]
    )

    result = await seed_shortlist_properties(db_session, registry=registry)

    properties = (
        await db_session.execute(select(Property).order_by(Property.id))
    ).scalars().all()
    aliases = (
        await db_session.execute(select(PropertyAlias).order_by(PropertyAlias.id))
    ).scalars().all()

    assert result.properties_created == 0
    assert result.properties_updated == 1
    assert len(properties) == 1
    assert properties[0].id == property_row.id
    assert properties[0].canonical_name == "V on Shenton"
    assert properties[0].normalized_name_key == "v on shenton"
    assert properties[0].resolution_status == "verified"
    assert properties[0].primary_source == "shortlist"
    assert properties[0].coordinate_source == "registry"
    assert properties[0].address == "5 Shenton Way"
    assert properties[0].district == 1
    assert [alias.alias for alias in aliases] == ["VOS"]


async def test_resolve_uses_conservative_fuzzy_match(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()

    resolver = PropertyResolver()
    result = await resolver.resolve(
        db_session,
        project_name="One Shentn",
        source_system="ura",
    )

    assert result.property_id == property_row.id
    assert result.matched_by == "fuzzy"
    assert result.created is False


async def test_fuzzy_match_scores_only_candidate_shortlist(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    candidate = Property(
        canonical_name="Alpha Tower",
        normalized_name_key="alpha tower",
        resolution_status="verified",
        primary_source="shortlist",
    )
    better_non_candidate = Property(
        canonical_name="Beta Tower",
        normalized_name_key="beta tower",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add_all([candidate, better_non_candidate])
    await db_session.flush()

    resolver = PropertyResolver(fuzzy_threshold=0.0, fuzzy_margin=0.0)

    async def _only_candidate(*_args: object, **_kwargs: object) -> list[int]:
        return [candidate.id]

    monkeypatch.setattr(resolver, "_find_fuzzy_candidate_ids", _only_candidate)

    match = await resolver._find_fuzzy_match(db_session, "beta tower")

    assert match is not None
    assert match.id == candidate.id


async def test_resolve_leaves_ambiguous_fuzzy_match_unresolved(
    db_session: AsyncSession,
) -> None:
    db_session.add_all(
        [
            Property(
                canonical_name="One Shenton Residence",
                normalized_name_key="one shenton residence",
                resolution_status="verified",
                primary_source="shortlist",
            ),
            Property(
                canonical_name="One Shenton Residences",
                normalized_name_key="one shenton residences",
                resolution_status="verified",
                primary_source="shortlist",
            ),
        ]
    )
    await db_session.flush()

    resolver = PropertyResolver()
    result = await resolver.resolve(
        db_session,
        project_name="One Shenton Residnce",
        source_system="ura",
        unresolved_status="unresolved",
    )

    created = await db_session.get(Property, result.property_id)

    assert created is not None
    assert created.canonical_name == "One Shenton Residnce"
    assert created.resolution_status == "unresolved"
    assert result.matched_by == "created"
    assert result.created is True


async def test_resolve_creates_unresolved_property_when_no_safe_match(
    db_session: AsyncSession,
) -> None:
    resolver = PropertyResolver()

    result = await resolver.resolve(
        db_session,
        project_name="Unmapped Tower 88",
        source_system="ura",
        unresolved_status="unresolved",
    )

    created = await db_session.get(Property, result.property_id)
    aliases = (
        await db_session.execute(
            select(PropertyAlias).where(PropertyAlias.property_id == result.property_id)
        )
    ).scalars().all()

    assert created is not None
    assert created.canonical_name == "Unmapped Tower 88"
    assert created.resolution_status == "unresolved"
    assert created.primary_source == "ura"
    assert result.matched_by == "created"
    assert result.created is True
    assert [alias.alias for alias in aliases] == ["Unmapped Tower 88"]
    assert aliases[0].source_system == "ura"


async def test_resolve_can_create_inferred_property_when_requested(
    db_session: AsyncSession,
) -> None:
    resolver = PropertyResolver()

    result = await resolver.resolve(
        db_session,
        project_name="Future Marina Suites",
        source_system="portal",
        unresolved_status="inferred",
    )

    created = await db_session.get(Property, result.property_id)

    assert created is not None
    assert created.canonical_name == "Future Marina Suites"
    assert created.resolution_status == "inferred"
    assert created.primary_source == "portal"
    assert result.matched_by == "created"
    assert result.created is True


async def test_resolve_exact_canonical_applies_coordinate_override(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    property_row = Property(
        canonical_name="The Sail @ Marina Bay",
        normalized_name_key="the sail marina bay",
        lat=1.280769,
        lon=103.852659,
        resolution_status="inferred",
        coordinate_source="listing",
        primary_source="ura",
        geocode_status="cooldown",
        geocode_onemap_failures=3,
        geocode_nominatim_failures=3,
    )
    db_session.add(property_row)
    await db_session.flush()

    monkeypatch.setattr(
        property_resolver_module,
        "resolve_property_coordinate_override",
        lambda _name, *, normalized_name_key=None: (1.281019, 103.852639),
        raising=False,
    )

    resolver = PropertyResolver()
    result = await resolver.resolve(
        db_session,
        project_name="The Sail @ Marina Bay",
        source_system="ura",
    )

    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert result.property_id == property_row.id
    assert result.matched_by == "exact_canonical"
    assert refreshed.lat == pytest.approx(1.281019)
    assert refreshed.lon == pytest.approx(103.852639)
    assert refreshed.coordinate_source == "override"
    assert refreshed.geocode_status == "resolved"
    assert refreshed.geocode_onemap_failures == 0
    assert refreshed.geocode_nominatim_failures == 0


async def test_apply_property_coordinate_overrides_updates_existing_rows(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    property_row = Property(
        canonical_name="The Sail @ Marina Bay",
        normalized_name_key="the sail marina bay",
        lat=1.280769,
        lon=103.852659,
        resolution_status="inferred",
        coordinate_source="listing",
        primary_source="ura",
        geocode_status="cooldown",
    )
    db_session.add(property_row)
    await db_session.flush()

    monkeypatch.setattr(
        property_resolver_module,
        "load_property_coordinate_overrides",
        lambda: {"the sail marina bay": (1.281019, 103.852639)},
    )

    updated = await apply_property_coordinate_overrides(db_session)

    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert updated == 1
    assert refreshed.lat == pytest.approx(1.281019)
    assert refreshed.lon == pytest.approx(103.852639)
    assert refreshed.coordinate_source == "override"
    assert refreshed.geocode_status == "resolved"


async def test_promote_property_tenure_sets_fields_when_missing(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()

    updated = await promote_property_tenure(
        db_session,
        property_id=property_row.id,
        tenure="99 yrs lease commencing from 2013",
        lease_commence_year=2013,
        lease_total_years=99,
    )

    refreshed = await db_session.get(Property, property_row.id)
    assert updated is True
    assert refreshed is not None
    assert refreshed.tenure == "99 yrs lease commencing from 2013"
    assert refreshed.lease_commence_year == 2013
    assert refreshed.lease_total_years == 99


async def test_promote_property_tenure_preserves_existing(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
        tenure="Freehold",
    )
    db_session.add(property_row)
    await db_session.flush()

    updated = await promote_property_tenure(
        db_session,
        property_id=property_row.id,
        tenure="99 yrs lease commencing from 2013",
        lease_commence_year=2013,
        lease_total_years=99,
    )

    refreshed = await db_session.get(Property, property_row.id)
    assert updated is False
    assert refreshed is not None
    assert refreshed.tenure == "Freehold"
    assert refreshed.lease_commence_year is None
    assert refreshed.lease_total_years is None


async def test_promote_property_tenure_noop_on_none_property_id(
    db_session: AsyncSession,
) -> None:
    updated = await promote_property_tenure(
        db_session,
        property_id=None,
        tenure="99 yrs lease commencing from 2013",
        lease_commence_year=2013,
        lease_total_years=99,
    )
    assert updated is False


async def test_promote_property_tenure_noop_on_empty_tenure(
    db_session: AsyncSession,
) -> None:
    property_row = Property(
        canonical_name="One Shenton",
        normalized_name_key="one shenton",
        resolution_status="verified",
        primary_source="shortlist",
    )
    db_session.add(property_row)
    await db_session.flush()

    updated = await promote_property_tenure(
        db_session,
        property_id=property_row.id,
        tenure=None,
        lease_commence_year=None,
        lease_total_years=None,
    )

    assert updated is False
    refreshed = await db_session.get(Property, property_row.id)
    assert refreshed is not None
    assert refreshed.tenure is None


async def test_resolve_never_merges_neighbouring_hdb_blocks(db_session: AsyncSession) -> None:
    resolver = PropertyResolver()
    first = await resolver.resolve(
        db_session, project_name="101 JURONG WEST ST 61", source_system="hdb"
    )
    second = await resolver.resolve(
        db_session, project_name="101A JURONG WEST ST 61", source_system="hdb"
    )

    assert second.created is True
    assert second.property_id != first.property_id
