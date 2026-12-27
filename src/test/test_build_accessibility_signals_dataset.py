"""Tests for _build_accessibility_signals_dataset in the static export service."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from main.models.heatmap_accessibility import (
    HeatmapAccessibilityRun,
    HeatmapAccessibilityScore,
)
from main.models.property import Property
from main.public_export.service import _build_accessibility_signals_dataset


def _required_coordinate(value: int | float | None) -> float:
    assert value is not None
    return float(value)


async def _seed_properties(session: AsyncSession) -> list[Property]:
    properties = [
        Property(
            canonical_name="One Shenton",
            normalized_name_key="oneshenton",
            address="1 Shenton Way",
            lat=1.2752,
            lon=103.8456,
            resolution_status="verified",
            coordinate_source="registry",
            primary_source="shortlist",
        ),
        Property(
            canonical_name="Marina Bay Residences",
            normalized_name_key="marinabayresidences",
            address="18 Marina Boulevard",
            lat=1.2812,
            lon=103.8535,
            resolution_status="verified",
            coordinate_source="registry",
            primary_source="shortlist",
        ),
    ]
    session.add_all(properties)
    await session.flush()
    return properties


async def _seed_accessibility_data(
    session: AsyncSession,
    properties: list[Property],
    *,
    use_family_signals: bool = True,
) -> HeatmapAccessibilityRun:
    run = HeatmapAccessibilityRun(
        as_of=date(2026, 3, 18),
        inputs_fingerprint="test-accessibility-signals-export",
        train_weight=0.5,
        bus_weight=0.3,
        facilities_weight=0.2,
        train_radius_m=1500.0,
        bus_radius_m=900.0,
        facilities_radius_m=1200.0,
        score_count=len(properties),
    )
    session.add(run)
    await session.flush()

    family_signals_a = (
        {"transport": 0.85, "food_retail": 0.6, "healthcare": 0.3}
        if use_family_signals
        else None
    )
    family_signals_b = (
        {"transport": 0.4, "food_retail": 0.9, "healthcare": 0.7}
        if use_family_signals
        else None
    )

    scores = [
        HeatmapAccessibilityScore(
            run_id=run.id,
            property_id=properties[0].id,
            lat=_required_coordinate(properties[0].lat),
            lon=_required_coordinate(properties[0].lon),
            train_proximity=0.9,
            bus_proximity=0.4,
            facilities_proximity=0.6,
            accessibility_score=0.72,
            family_signals=family_signals_a,
        ),
        HeatmapAccessibilityScore(
            run_id=run.id,
            property_id=properties[1].id,
            lat=_required_coordinate(properties[1].lat),
            lon=_required_coordinate(properties[1].lon),
            train_proximity=0.5,
            bus_proximity=0.8,
            facilities_proximity=0.3,
            accessibility_score=0.55,
            family_signals=family_signals_b,
        ),
    ]
    session.add_all(scores)
    await session.flush()
    return run


@pytest.mark.asyncio
async def test_build_accessibility_signals_dataset_with_family_signals(
    db_session: AsyncSession,
) -> None:
    """Builder emits per-property signals from family_signals column."""
    properties = await _seed_properties(db_session)
    run = await _seed_accessibility_data(db_session, properties, use_family_signals=True)

    relative_path, payload, metadata = await _build_accessibility_signals_dataset(
        session=db_session,
        relative_path="datasets/accessibility-signals.json.gz",
        git_revision="abc123",
    )

    assert relative_path == "datasets/accessibility-signals.json.gz"
    assert payload["total"] == 2
    assert len(payload["items"]) == 2
    assert sorted(payload["dimensions"]) == ["food_retail", "healthcare", "transport"]

    # Check item structure.
    item0 = payload["items"][0]
    assert item0["project"] == "One Shenton"
    assert item0["project_key"] == "oneshenton"
    assert item0["lat"] == pytest.approx(1.2752, abs=0.001)
    assert item0["lon"] == pytest.approx(103.8456, abs=0.001)
    assert item0["signals"]["transport"] == pytest.approx(0.85, abs=0.01)
    assert item0["signals"]["food_retail"] == pytest.approx(0.6, abs=0.01)

    # Check metadata.
    assert metadata["record_count"] == 2
    assert metadata["run_id"] == run.id
    assert metadata["as_of"] == "2026-03-18"
    assert metadata["dimension_count"] == 3


@pytest.mark.asyncio
async def test_build_accessibility_signals_dataset_skips_rows_without_family_signals(
    db_session: AsyncSession,
) -> None:
    """Builder emits only live family-signals rows and skips legacy-only rows."""
    properties = await _seed_properties(db_session)
    await _seed_accessibility_data(db_session, properties, use_family_signals=False)

    _, payload, _ = await _build_accessibility_signals_dataset(
        session=db_session,
        relative_path="datasets/accessibility-signals.json.gz",
        git_revision=None,
    )

    assert payload["total"] == 0
    assert payload["items"] == []
    assert payload["dimensions"] == []


@pytest.mark.asyncio
async def test_build_accessibility_signals_dataset_empty_when_no_run(
    db_session: AsyncSession,
) -> None:
    """Builder returns empty dataset when no accessibility run exists."""
    _, payload, metadata = await _build_accessibility_signals_dataset(
        session=db_session,
        relative_path="datasets/accessibility-signals.json.gz",
        git_revision=None,
    )

    assert payload["total"] == 0
    assert payload["items"] == []
    assert payload["dimensions"] == []
    assert metadata["record_count"] == 0
