from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from main.models.geodata import (
    Amenity,
    FacilityFamily,
    FacilityType,
    GeoLifecycleStatus,
    RailStation,
)
from main.models.heatmap_accessibility import (
    HeatmapAccessibilityRun,
    HeatmapAccessibilityScore,
)
from main.models.property import Property
from main.models.transaction import Transaction
from main.services.heatmap_accessibility import (
    _load_property_latest_psf,
    apply_weights,
    load_accessibility_weight_presets,
    load_heatmap_accessibility_config,
    load_latest_accessibility_scores,
    precompute_heatmap_accessibility_scores,
)
from main.services.neighborhood_scoring import haversine_distance_m


def _scoring_config(
    *,
    train_weight: float = 0.5,
    bus_weight: float = 0.3,
    facilities_weight: float = 0.2,
) -> dict[str, object]:
    return {
        "heatmap_accessibility_scoring": {
            "weights": {
                "train_proximity": train_weight,
                "bus_proximity": bus_weight,
                "facilities_proximity": facilities_weight,
            },
            "radius_m": {
                "train_proximity": 1500,
                "bus_proximity": 900,
                "facilities_proximity": 1200,
            },
        }
    }


async def _seed_accessibility_inputs(session: AsyncSession) -> int:
    transport_family = (
        await session.execute(
            select(FacilityFamily).where(FacilityFamily.code == "transport")
        )
    ).scalar_one_or_none()
    if transport_family is None:
        transport_family = FacilityFamily(
            code="transport",
            display_name="Transport",
        )
        session.add(transport_family)
        await session.flush()

    food_family = (
        await session.execute(
            select(FacilityFamily).where(FacilityFamily.code == "food_retail")
        )
    ).scalar_one_or_none()
    if food_family is None:
        food_family = FacilityFamily(
            code="food_retail",
            display_name="Food & Retail",
        )
        session.add(food_family)
        await session.flush()

    bus_type = (
        await session.execute(
            select(FacilityType).where(FacilityType.code == "bus_stop")
        )
    ).scalar_one_or_none()
    if bus_type is None:
        bus_type = FacilityType(
            facility_family_id=transport_family.id,
            code="bus_stop",
            display_name="Bus Stop",
        )
        session.add(bus_type)
        await session.flush()

    hawker_type = (
        await session.execute(
            select(FacilityType).where(FacilityType.code == "hawker_centre")
        )
    ).scalar_one_or_none()
    if hawker_type is None:
        hawker_type = FacilityType(
            facility_family_id=food_family.id,
            code="hawker_centre",
            display_name="Hawker Centre",
        )
        session.add(hawker_type)
        await session.flush()

    prop = Property(
        canonical_name="Accessibility Tower",
        normalized_name_key="accessibilitytower",
        lat=1.3000,
        lon=103.8000,
        resolution_status="verified",
        primary_source="test",
    )
    session.add(prop)
    await session.flush()

    session.add(
        RailStation(
            station_code="TS1",
            name="Test Station",
            lat=1.3000,
            lon=103.8000,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
        )
    )
    session.add(
        Amenity(
            amenity_id="BUS-1",
            name="Bus Stop 1",
            facility_type_id=bus_type.id,
            lat=1.3008,
            lon=103.8000,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
            primary_source_system="test",
            primary_source_reference="bus-1",
        )
    )
    session.add(
        Amenity(
            amenity_id="FAC-1",
            name="Hawker 1",
            facility_type_id=hawker_type.id,
            lat=1.3000,
            lon=103.8010,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
            primary_source_system="test",
            primary_source_reference="fac-1",
        )
    )
    await session.commit()
    return prop.id


def test_load_heatmap_accessibility_config_defaults_when_weights_invalid() -> None:
    config = load_heatmap_accessibility_config(
        {
            "heatmap_accessibility_scoring": {
                "weights": {
                    "train_proximity": -1,
                    "bus_proximity": -1,
                    "facilities_proximity": -1,
                },
            }
        }
    )

    assert config.train_weight == pytest.approx(0.5)
    assert config.bus_weight == pytest.approx(0.3)
    assert config.facilities_weight == pytest.approx(0.2)
    assert config.total_weight == pytest.approx(1.0)
    assert config.train_multiline_bonus_weight == pytest.approx(0.3)
    assert config.train_multiline_decay == pytest.approx(0.6)
    assert config.train_multiline_radius_m == pytest.approx(2500.0)


def test_load_heatmap_accessibility_config_reads_train_multiline_params() -> None:
    config = load_heatmap_accessibility_config(
        {
            "heatmap_accessibility_scoring": {
                "train_station_multiline": {
                    "bonus_weight": 0.42,
                    "decay": 0.75,
                    "radius_m": 3100,
                }
            }
        }
    )

    assert config.train_multiline_bonus_weight == pytest.approx(0.42)
    assert config.train_multiline_decay == pytest.approx(0.75)
    assert config.train_multiline_radius_m == pytest.approx(3100.0)


async def test_precompute_accessibility_scores_is_deterministic(
    db_session: AsyncSession,
) -> None:
    prop_id = await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)

    first = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(),
        as_of=as_of,
    )
    await db_session.commit()

    assert first.reused_existing_run is False
    assert first.score_count == 1

    second = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(),
        as_of=as_of,
    )
    await db_session.commit()

    assert second.reused_existing_run is True
    assert second.run_id == first.run_id
    assert second.inputs_fingerprint == first.inputs_fingerprint

    latest_run, latest_scores = await load_latest_accessibility_scores(db_session)
    assert latest_run is not None
    assert latest_run.id == first.run_id
    assert len(latest_scores) == 1
    assert latest_scores[0].property_id == prop_id
    assert latest_scores[0].train_proximity == pytest.approx(1.0)
    assert latest_scores[0].bus_proximity > 0.0
    assert latest_scores[0].facilities_proximity > 0.0
    assert 0.0 <= latest_scores[0].accessibility_score <= 1.0


async def test_precompute_refreshes_when_weights_change(
    db_session: AsyncSession,
) -> None:
    await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)

    first = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(
            train_weight=0.8,
            bus_weight=0.1,
            facilities_weight=0.1,
        ),
        as_of=as_of,
    )
    await db_session.commit()

    first_score = (
        await db_session.execute(
            select(HeatmapAccessibilityScore.accessibility_score).where(
                HeatmapAccessibilityScore.run_id == first.run_id
            )
        )
    ).scalar_one()

    second = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(
            train_weight=0.2,
            bus_weight=0.6,
            facilities_weight=0.2,
        ),
        as_of=as_of,
    )
    await db_session.commit()

    assert second.reused_existing_run is False
    assert second.run_id != first.run_id

    second_score = (
        await db_session.execute(
            select(HeatmapAccessibilityScore.accessibility_score).where(
                HeatmapAccessibilityScore.run_id == second.run_id
            )
        )
    ).scalar_one()
    assert second_score != first_score


async def test_precompute_refreshes_when_geodata_inputs_change(
    db_session: AsyncSession,
) -> None:
    await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)
    config = _scoring_config()

    first = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=config,
        as_of=as_of,
    )
    await db_session.commit()

    first_score = (
        await db_session.execute(
            select(HeatmapAccessibilityScore.accessibility_score).where(
                HeatmapAccessibilityScore.run_id == first.run_id
            )
        )
    ).scalar_one()

    bus_stop = (
        await db_session.execute(
            select(Amenity)
            .join(FacilityType, FacilityType.id == Amenity.facility_type_id)
            .where(FacilityType.code == "bus_stop")
        )
    ).scalar_one()
    bus_stop.lat = 1.3001
    bus_stop.lon = 103.8000
    await db_session.commit()

    second = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=config,
        as_of=as_of,
    )
    await db_session.commit()

    assert second.reused_existing_run is False
    assert second.run_id != first.run_id

    second_score = (
        await db_session.execute(
            select(HeatmapAccessibilityScore.accessibility_score).where(
                HeatmapAccessibilityScore.run_id == second.run_id
            )
        )
    ).scalar_one()
    assert second_score > first_score

    run_count = await db_session.scalar(select(func.count()).select_from(HeatmapAccessibilityRun))
    assert run_count == 2


# ---------------------------------------------------------------------------
# Per-family precomputation tests
# ---------------------------------------------------------------------------


async def test_precompute_stores_per_family_signals(
    db_session: AsyncSession,
) -> None:
    """Precomputed rows include a family_signals dict with one entry per active family."""
    await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)

    result = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(),
        as_of=as_of,
    )
    await db_session.commit()

    score_row = (
        await db_session.execute(
            select(HeatmapAccessibilityScore).where(
                HeatmapAccessibilityScore.run_id == result.run_id
            )
        )
    ).scalar_one()

    assert score_row.family_signals is not None
    # We seeded two families: transport and food_retail.
    assert "transport" in score_row.family_signals
    assert "food_retail" in score_row.family_signals
    # Each signal must be in [0.0, 1.0].
    for code, signal in score_row.family_signals.items():
        assert 0.0 <= signal <= 1.0, f"Signal for {code!r} out of range: {signal}"


async def test_precompute_refreshes_when_new_family_added(
    db_session: AsyncSession,
) -> None:
    """Adding a FacilityFamily changes the fingerprint and forces recomputation."""
    await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)
    config = _scoring_config()

    first = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=config,
        as_of=as_of,
    )
    await db_session.commit()

    # Add a new facility family.
    new_family = FacilityFamily(code="healthcare", display_name="Healthcare")
    db_session.add(new_family)
    await db_session.commit()

    second = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=config,
        as_of=as_of,
    )
    await db_session.commit()

    # New family triggers a fresh run.
    assert second.reused_existing_run is False
    assert second.run_id != first.run_id
    assert second.inputs_fingerprint != first.inputs_fingerprint

    # New run's scores include the new family.
    score_row = (
        await db_session.execute(
            select(HeatmapAccessibilityScore).where(
                HeatmapAccessibilityScore.run_id == second.run_id
            )
        )
    ).scalar_one()
    assert score_row.family_signals is not None
    assert "healthcare" in score_row.family_signals


async def test_precompute_transport_signal_nonzero_when_near_station(
    db_session: AsyncSession,
) -> None:
    """Transport family signal is > 0 when a station is close by."""
    await _seed_accessibility_inputs(db_session)
    as_of = date(2026, 3, 17)

    result = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(),
        as_of=as_of,
    )
    await db_session.commit()

    score_row = (
        await db_session.execute(
            select(HeatmapAccessibilityScore).where(
                HeatmapAccessibilityScore.run_id == result.run_id
            )
        )
    ).scalar_one()

    assert score_row.family_signals is not None
    assert score_row.family_signals.get("transport", 0.0) > 0.0


# ---------------------------------------------------------------------------
# apply_weights normalization contract tests
# ---------------------------------------------------------------------------


def test_apply_weights_normalizes_to_sum_to_1() -> None:
    """Weights are normalized so the result is a weighted average."""
    # transport: 80, education: 40, healthcare: 0  (from spec example)
    signals = {"transport": 1.0, "education": 0.5, "healthcare": 0.8}
    weights = {"transport": 80, "education": 40, "healthcare": 0}

    result = apply_weights(signals, weights)

    # Normalized: transport 80/120 = 0.667, education 40/120 = 0.333
    expected = (1.0 * 80 + 0.5 * 40) / (80 + 40)
    assert result == pytest.approx(expected, rel=1e-5)


def test_apply_weights_excludes_zero_weight_dimensions() -> None:
    """Zero-weight dimensions do not contribute to the weighted score."""
    signals = {"transport": 1.0, "healthcare": 0.0}
    weights = {"transport": 50, "healthcare": 0}

    result = apply_weights(signals, weights)

    # Only transport contributes (normalized weight = 1.0).
    assert result == pytest.approx(1.0)


def test_apply_weights_all_zero_uses_default_fallback() -> None:
    """When all weights are zero, default_weights are applied instead."""
    signals = {"transport": 0.8, "education": 0.4}
    weights = {"transport": 0, "education": 0}
    default_weights = {"transport": 50, "education": 50}

    result = apply_weights(signals, weights, default_weights=default_weights)

    # Equal weights → average of signals.
    expected = (0.8 * 50 + 0.4 * 50) / (50 + 50)
    assert result == pytest.approx(expected)


def test_apply_weights_all_zero_no_default_returns_zero() -> None:
    """All-zero weights with no default fallback returns 0.0."""
    signals = {"transport": 0.8}
    weights = {"transport": 0}

    result = apply_weights(signals, weights)

    assert result == pytest.approx(0.0)


def test_apply_weights_unknown_codes_silently_ignored() -> None:
    """Family codes not present in signals dict are silently dropped."""
    signals = {"transport": 0.9}
    weights = {"transport": 50, "unknown_family": 100}

    result = apply_weights(signals, weights)

    # Only transport is a known signal; unknown_family is dropped.
    assert result == pytest.approx(0.9)


def test_apply_weights_empty_signals_returns_zero() -> None:
    """Empty signals dict with any weights returns 0.0."""
    result = apply_weights({}, {"transport": 80})
    assert result == pytest.approx(0.0)


def test_apply_weights_transport_healthcare_example_from_spec() -> None:
    """Replicate the spec example: transport=80, education=40, healthcare=0."""
    signals = {"transport": 1.0, "education": 0.5, "healthcare": 0.0}
    weights = {"transport": 80, "education": 40, "healthcare": 0}

    result = apply_weights(signals, weights)

    # transport normalized to 80/120 ≈ 0.667, education to 40/120 ≈ 0.333
    transport_norm = 80 / 120
    education_norm = 40 / 120
    expected = (1.0 * transport_norm) + (0.5 * education_norm)
    assert result == pytest.approx(expected, rel=1e-5)


def test_apply_weights_result_in_unit_interval() -> None:
    """apply_weights always returns a value in [0.0, 1.0]."""
    signals = {"a": 0.3, "b": 0.7, "c": 1.0}
    weights = {"a": 10, "b": 30, "c": 60}

    result = apply_weights(signals, weights)

    assert 0.0 <= result <= 1.0


# ---------------------------------------------------------------------------
# load_accessibility_weight_presets tests
# ---------------------------------------------------------------------------


def test_load_accessibility_weight_presets_returns_builtin_presets() -> None:
    """Config with four presets returns all four, marked builtin=True."""
    config = {
        "accessibility_weight_presets": [
            {
                "name": "Default",
                "description": "Balanced.",
                "weights": {"transport": 50, "education": 20},
            },
            {
                "name": "Families",
                "description": "Family-oriented.",
                "weights": {"transport": 30, "education": 50},
            },
        ]
    }

    presets = load_accessibility_weight_presets(config)

    assert len(presets) == 2
    assert presets[0].name == "Default"
    assert presets[0].builtin is True
    assert presets[0].weights["transport"] == 50
    assert presets[1].name == "Families"
    assert presets[1].builtin is True


def test_load_accessibility_weight_presets_empty_when_absent() -> None:
    """Returns empty list when section is absent."""
    presets = load_accessibility_weight_presets({})
    assert presets == []


def test_load_accessibility_weight_presets_clamps_out_of_range_weights() -> None:
    """Weights outside [0, 100] are clamped."""
    config = {
        "accessibility_weight_presets": [
            {
                "name": "Test",
                "weights": {"transport": 150, "education": -5},
            }
        ]
    }
    presets = load_accessibility_weight_presets(config)
    assert len(presets) == 1
    assert presets[0].weights["transport"] == 100
    assert presets[0].weights["education"] == 0


def test_load_accessibility_weight_presets_skips_invalid_items() -> None:
    """Items without a name or weights dict are skipped."""
    config = {
        "accessibility_weight_presets": [
            {"description": "No name, no weights"},
            {"name": "", "weights": {"transport": 10}},
            {"name": "Valid", "weights": {"transport": 50}},
        ]
    }
    presets = load_accessibility_weight_presets(config)
    assert len(presets) == 1
    assert presets[0].name == "Valid"


# ---------------------------------------------------------------------------
# Integration: objective school proximity without retired school_quality
# ---------------------------------------------------------------------------


async def _seed_with_primary_school(
    session: AsyncSession,
    *,
    school_name: str = "NANYANG PRIMARY SCHOOL",
    school_lat: float = 1.3005,
    school_lon: float = 103.8000,
) -> int:
    """Seed a minimal dataset that includes a primary_school amenity."""
    transport_family = (
        await session.execute(
            select(FacilityFamily).where(FacilityFamily.code == "transport")
        )
    ).scalar_one_or_none()
    if transport_family is None:
        transport_family = FacilityFamily(code="transport", display_name="Transport")
        session.add(transport_family)
        await session.flush()

    school_family = (
        await session.execute(
            select(FacilityFamily).where(FacilityFamily.code == "school")
        )
    ).scalar_one_or_none()
    if school_family is None:
        school_family = FacilityFamily(code="school", display_name="School")
        session.add(school_family)
        await session.flush()

    bus_type = (
        await session.execute(
            select(FacilityType).where(FacilityType.code == "bus_stop")
        )
    ).scalar_one_or_none()
    if bus_type is None:
        bus_type = FacilityType(
            facility_family_id=transport_family.id,
            code="bus_stop",
            display_name="Bus Stop",
        )
        session.add(bus_type)
        await session.flush()

    primary_type = (
        await session.execute(
            select(FacilityType).where(FacilityType.code == "primary_school")
        )
    ).scalar_one_or_none()
    if primary_type is None:
        primary_type = FacilityType(
            facility_family_id=school_family.id,
            code="primary_school",
            display_name="Primary School",
        )
        session.add(primary_type)
        await session.flush()

    prop = Property(
        canonical_name="School Proximity Tower",
        normalized_name_key="schoolproximitytower",
        lat=1.3000,
        lon=103.8000,
        resolution_status="verified",
        primary_source="test",
    )
    session.add(prop)
    await session.flush()

    session.add(
        RailStation(
            station_code="TS99",
            name="Test Station 99",
            lat=1.3100,
            lon=103.8000,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
        )
    )
    session.add(
        Amenity(
            amenity_id="BUS-99",
            name="Bus Stop 99",
            facility_type_id=bus_type.id,
            lat=1.3080,
            lon=103.8000,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
            primary_source_system="test",
            primary_source_reference="bus-99",
        )
    )
    session.add(
        Amenity(
            amenity_id="SCH-PRIMARY-99",
            name=school_name,
            facility_type_id=primary_type.id,
            lat=school_lat,
            lon=school_lon,
            status=GeoLifecycleStatus.OPERATIONAL,
            effective_from=date(2020, 1, 1),
            effective_to=None,
            primary_source_system="test",
            primary_source_reference="sch-primary-99",
        )
    )
    await session.commit()
    return prop.id


async def test_precompute_omits_school_quality_and_keeps_objective_school_proximity(
    db_session: AsyncSession,
) -> None:
    """Precomputed family_signals emits objective school proximity and omits school_quality."""
    await _seed_with_primary_school(db_session, school_name="NANYANG PRIMARY SCHOOL")
    as_of = date(2026, 3, 17)

    result = await precompute_heatmap_accessibility_scores(
        db_session,
        scoring_config=_scoring_config(),
        as_of=as_of,
    )
    await db_session.commit()

    score_row = (
        await db_session.execute(
            select(HeatmapAccessibilityScore).where(
                HeatmapAccessibilityScore.run_id == result.run_id
            )
        )
    ).scalar_one()

    assert score_row.family_signals is not None
    assert "school_quality" not in score_row.family_signals
    assert "school" in score_row.family_signals
    assert 0.0 < score_row.family_signals["school"] <= 1.0


# ---------------------------------------------------------------------------
# NumPy vectorized helper unit tests
# ---------------------------------------------------------------------------


def test_vec_haversine_distances_m_agrees_with_scalar() -> None:
    """Vectorized haversine distances match the scalar implementation."""
    import numpy as np

    from main.services.heatmap_accessibility import _vec_haversine_distances_m

    prop_lats = np.array([1.3, 1.28], dtype=np.float64)
    prop_lons = np.array([103.8, 103.85], dtype=np.float64)
    point_lats = np.array([1.3, 1.31, 1.28], dtype=np.float64)
    point_lons = np.array([103.8, 103.8, 103.86], dtype=np.float64)

    dist_matrix = _vec_haversine_distances_m(prop_lats, prop_lons, point_lats, point_lons)
    assert dist_matrix.shape == (2, 3)

    # Spot-check: property 0 → point 0 should be ~0m (same coords).
    assert dist_matrix[0, 0] == pytest.approx(0.0, abs=1e-3)

    # Cross-check against scalar haversine for property 1 → point 2.
    expected = haversine_distance_m(
        float(prop_lats[1]), float(prop_lons[1]),
        float(point_lats[2]), float(point_lons[2]),
    )
    assert dist_matrix[1, 2] == pytest.approx(expected, rel=1e-6)


def test_vec_min_distances_m_returns_minimum_per_row() -> None:
    """_vec_min_distances_m returns the row-wise minimum of the distance matrix."""
    import numpy as np

    from main.services.heatmap_accessibility import _vec_min_distances_m

    dist = np.array([[100.0, 50.0, 200.0], [300.0, 10.0, 150.0]], dtype=np.float64)
    mins = _vec_min_distances_m(dist)

    assert mins.shape == (2,)
    assert mins[0] == pytest.approx(50.0)
    assert mins[1] == pytest.approx(10.0)


def test_vec_min_distances_m_returns_inf_for_empty_points() -> None:
    """When no points exist (M=0), all minimum distances are +inf."""
    import numpy as np

    from main.services.heatmap_accessibility import _vec_min_distances_m

    dist = np.empty((3, 0), dtype=np.float64)
    mins = _vec_min_distances_m(dist)

    assert mins.shape == (3,)
    assert all(np.isinf(mins))


def test_vec_proximity_signals_agrees_with_scalar() -> None:
    """Vectorized proximity signals match the scalar _proximity_signal function."""
    import numpy as np

    from main.services.heatmap_accessibility import (
        _proximity_signal,
        _vec_proximity_signals,
    )

    min_dists = np.array([0.0, 500.0, 1200.0, 2000.0], dtype=np.float64)
    radius_m = 1500.0

    vec_result = _vec_proximity_signals(min_dists, radius_m)

    for i, d in enumerate(min_dists):
        expected = _proximity_signal(float(d), radius_m)
        assert vec_result[i] == pytest.approx(expected, abs=1e-9)


def test_vec_compose_train_line_proximity_applies_bonus_and_decay() -> None:
    """Nearest-per-line train signal composition applies diminishing-return bonus."""
    import numpy as np

    from main.services.heatmap_accessibility import _vec_compose_train_line_proximity

    line_1 = np.array([0.50, 0.80], dtype=np.float64)
    line_2 = np.array([0.50, 0.20], dtype=np.float64)
    line_3 = np.array([0.10, 0.10], dtype=np.float64)

    result = _vec_compose_train_line_proximity(
        [line_1, line_2, line_3],
        n_props=2,
        bonus_weight=0.3,
        decay=0.6,
    )

    # Property 0: 0.5 + 0.3 * (0.5 + 0.6*0.1) = 0.668
    assert result[0] == pytest.approx(0.668, abs=1e-9)
    # Property 1: 0.8 + 0.3 * (0.2 + 0.6*0.1) = 0.878
    assert result[1] == pytest.approx(0.878, abs=1e-9)


async def test_value_score_counts_freehold_sales(db_session: AsyncSession) -> None:
    for n, tenure in enumerate(["Freehold", "999999 yrs lease commencing from 1958", "", None]):
        home = Property(
            canonical_name=f"HOME {n}",
            normalized_name_key=f"home {n}",
            resolution_status="verified",
            primary_source="ura",
        )
        db_session.add(home)
        await db_session.flush()
        db_session.add(
            Transaction(
                property_id=home.id,
                project=home.canonical_name,
                property_type="condo",
                source="URA",
                size_sqft=1000,
                price_sgd=2_000_000,
                psf=2000,
                tenure=tenure,
                contract_date=datetime(2026, 11, 1),
                fetched_at=datetime(2026, 12, 1),
            )
        )
    await db_session.flush()

    latest = await _load_property_latest_psf(db_session)

    # A blank tenure is unknown, not freehold.
    assert sorted(latest.values()) == [(2000.0, 1000.0, None, None)] * 2


# --- Wave 1 regression tests (S5-01, SF-03, S5-03) ---


async def test_school_quality_is_retired_from_config_heatmap_and_dimensions() -> None:
    import inspect
    from types import SimpleNamespace

    import main.services.heatmap_accessibility as heatmap_mod
    from main.application.queries.configuration import query_accessibility_dimensions

    repo_root = Path(__file__).resolve().parents[2]
    assert not (repo_root / "config" / "school_quality.yaml").exists()

    for retired_attr in (
        "load_school_quality_scores",
        "_compute_school_quality_signal",
        "_vec_school_quality_signals",
        "_load_primary_school_points_with_quality",
        "_school_distance_band_multiplier",
        "_SCHOOL_QUALITY_CONFIG_PATH",
        "_SCHOOL_QUALITY_SIGNAL_KEY",
    ):
        assert not hasattr(heatmap_mod, retired_attr), (
            f"Retired attribute {retired_attr!r} should not exist on heatmap_accessibility"
        )

    assert "school_quality_scores" not in inspect.signature(
        heatmap_mod._inputs_fingerprint
    ).parameters

    class _FamiliesResult:
        def all(self) -> list[object]:
            return [SimpleNamespace(code="school", display_name="School")]

    class _FakeSession:
        async def execute(self, _stmt: object) -> _FamiliesResult:
            return _FamiliesResult()

    dims = await query_accessibility_dimensions(_FakeSession())  # type: ignore[arg-type]
    codes = {d.code for d in dims}
    names = {d.display_name for d in dims}
    assert "school_quality" not in codes
    assert "Top Pri Schs" not in names
    assert "school" in codes


async def test_heatmap_scoring_emits_objective_school_without_school_quality(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Running precompute without DB emits objective school proximity and never school_quality."""
    import numpy as np

    import main.services.heatmap_accessibility as heatmap_mod

    async def _fake_snapshot(_session: object, *, as_of: date) -> dict[str, object]:
        return {
            "property_anchor_count": 1,
            "property_anchor_updated_at": None,
            "train_point_count": 1,
            "train_points_updated_at": None,
            "bus_point_count": 1,
            "bus_points_updated_at": None,
            "facilities_point_count": 1,
            "facilities_points_updated_at": None,
            "facility_family_codes": ["school"],
            "transaction_count_with_psf": 0,
            "transaction_max_contract_date": None,
            "expressway_line_count": 0,
            "expressway_line_updated_at": None,
            "expressway_segment_count": 0,
            "expressway_segment_updated_at": None,
        }

    async def _fake_anchors(_session: object) -> list[tuple[int, float, float]]:
        return [(42, 1.3000, 103.8000)]

    async def _fake_points(_session: object, *, as_of: date) -> list[tuple[float, float]]:
        return [(1.3050, 103.8000)]

    async def _fake_by_line(
        _session: object, *, as_of: date
    ) -> dict[str, list[tuple[float, float]]]:
        return {}

    async def _fake_families(_session: object) -> list[tuple[str, str]]:
        return [("school", "School")]

    async def _fake_family_points(
        _session: object, *, family_code: str, as_of: date
    ) -> list[tuple[float, float]]:
        assert family_code == "school"
        return [(1.3005, 103.8000)]

    async def _fake_psf_buckets(_session: object, *, as_of: date) -> dict[int, list[float]]:
        return {}

    async def _fake_window_psf(_session: object, *, as_of: date) -> dict[int, object]:
        return {}

    async def _fake_expressway(
        _session: object,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        empty = np.empty(0, dtype=np.float64)
        return (empty, empty, empty, empty)

    class _NoExistingRun:
        def scalar_one_or_none(self) -> None:
            return None

    added_scores: list[HeatmapAccessibilityScore] = []

    class _FakeSession:
        async def execute(self, _stmt: object) -> _NoExistingRun:
            return _NoExistingRun()

        def add(self, run: HeatmapAccessibilityRun) -> None:
            run.id = 77

        def add_all(self, scores: list[HeatmapAccessibilityScore]) -> None:
            added_scores.extend(scores)

        async def flush(self) -> None:
            return None

    monkeypatch.setattr(heatmap_mod, "_geodata_input_snapshot", _fake_snapshot)
    monkeypatch.setattr(heatmap_mod, "_load_property_anchors", _fake_anchors)
    monkeypatch.setattr(heatmap_mod, "_load_operational_train_points", _fake_points)
    monkeypatch.setattr(heatmap_mod, "_load_operational_train_points_by_line", _fake_by_line)
    monkeypatch.setattr(heatmap_mod, "_load_operational_bus_points", _fake_points)
    monkeypatch.setattr(heatmap_mod, "_load_operational_facility_points", _fake_points)
    monkeypatch.setattr(heatmap_mod, "_load_active_facility_families", _fake_families)
    monkeypatch.setattr(heatmap_mod, "_load_family_amenity_points", _fake_family_points)
    monkeypatch.setattr(heatmap_mod, "_load_psf_by_sqft_bucket", _fake_psf_buckets)
    monkeypatch.setattr(heatmap_mod, "_load_property_window_psf", _fake_window_psf)
    monkeypatch.setattr(heatmap_mod, "_load_expressway_sub_segments", _fake_expressway)

    result = await precompute_heatmap_accessibility_scores(
        _FakeSession(),  # type: ignore[arg-type]
        scoring_config=_scoring_config(),
        as_of=date(2026, 6, 15),
    )

    assert result.run_id == 77
    assert result.score_count == 1
    assert len(added_scores) == 1
    signals = added_scores[0].family_signals
    assert signals is not None
    assert "school_quality" not in signals
    assert "school" in signals
    assert signals["school"] > 0.95
    assert "centrality" in signals
    assert "expressway" in signals


def test_remaining_lease_years_and_value_signal_do_not_upgrade_unknown_to_freehold() -> None:
    from main.services.heatmap_accessibility import (
        _compute_value_for_money_signal,
        _remaining_lease_years,
    )

    # Unknown lease (total_years=None without freehold evidence) returns None, never 120.
    assert _remaining_lease_years(None, None, 2026) is None
    assert _remaining_lease_years(None, None, 2026, tenure="") is None
    # Explicit freehold or >=500 years uses 120-year equivalent.
    assert _remaining_lease_years(None, None, 2026, is_freehold=True) == 120.0
    assert _remaining_lease_years(None, None, 2026, tenure="Freehold") == 120.0
    assert _remaining_lease_years(1885, 999, 2026) == 120.0
    # 99-year lease depends on passed current_year (as_of.year).
    assert _remaining_lease_years(2000, 99, 2026) == 73.0
    assert _remaining_lease_years(2000, 99, 2030) == 69.0

    buckets = {3: [10.0, 15.0, 20.0, 25.0, 30.0]}
    # Unknown lease returns None instead of computing a bogus freehold score.
    assert _compute_value_for_money_signal(
        1500.0, 1000.0, buckets, lease_commence_year=None, lease_total_years=None, current_year=2026
    ) is None
    # Explicit freehold computes a score cleanly.
    fh_score = _compute_value_for_money_signal(
        1500.0, 1000.0, buckets, current_year=2026, is_freehold=True
    )
    assert fh_score is not None and 0.0 <= fh_score <= 1.0
    # A later as_of year reduces remaining lease -> raises normalized PSF -> lowers value score.
    score_2026 = _compute_value_for_money_signal(
        1500.0, 1000.0, buckets, lease_commence_year=1990, lease_total_years=99, current_year=2026
    )
    score_2050 = _compute_value_for_money_signal(
        1500.0, 1000.0, buckets, lease_commence_year=1990, lease_total_years=99, current_year=2050
    )
    assert score_2026 is not None and score_2050 is not None
    assert score_2050 < score_2026


async def test_load_property_window_psf_computes_deterministic_median_and_recency_window() -> None:
    from types import SimpleNamespace

    from main.services.heatmap_accessibility import (
        _load_property_window_psf,
        _value_window_bounds,
    )

    start_dt, end_dt = _value_window_bounds(date(2026, 6, 15))
    assert start_dt == datetime(2023, 6, 15, 0, 0, 0)
    assert end_dt == datetime(2026, 6, 15, 23, 59, 59, 999999)

    fake_rows = [
        SimpleNamespace(
            property_id=10,
            psf=1800.0,
            size_sqft=1000.0,
            lease_commence_year=2015,
            lease_total_years=99,
            tenure="99 yrs lease commencing from 2015",
            contract_date=datetime(2026, 5, 1),
            id=3,
        ),
        SimpleNamespace(
            property_id=10,
            psf=1500.0,
            size_sqft=900.0,
            lease_commence_year=2015,
            lease_total_years=99,
            tenure="99 yrs lease commencing from 2015",
            contract_date=datetime(2026, 5, 1),
            id=2,
        ),
        SimpleNamespace(
            property_id=10,
            psf=1200.0,
            size_sqft=800.0,
            lease_commence_year=2015,
            lease_total_years=99,
            tenure="99 yrs lease commencing from 2015",
            contract_date=datetime(2025, 11, 1),
            id=1,
        ),
        SimpleNamespace(
            property_id=11,
            psf=2200.0,
            size_sqft=1100.0,
            lease_commence_year=None,
            lease_total_years=None,
            tenure="Freehold",
            contract_date=datetime(2026, 4, 1),
            id=4,
        ),
    ]

    class _Result:
        def all(self) -> list[object]:
            return fake_rows

    captured: list[object] = []

    class _FakeSession:
        async def execute(self, stmt: object) -> _Result:
            captured.append(stmt)
            return _Result()

    summaries = await _load_property_window_psf(
        _FakeSession(),  # type: ignore[arg-type]
        as_of=date(2026, 6, 15),
    )
    assert summaries[10].psf == pytest.approx(1500.0)
    assert summaries[10].size_sqft == pytest.approx(900.0)
    assert summaries[10].is_freehold is False
    assert summaries[11].psf == pytest.approx(2200.0)
    assert summaries[11].is_freehold is True
    # Confirm query does NOT use unordered DISTINCT ON and scopes by contract_date window.
    sql_text = str(captured[0])
    assert "DISTINCT" not in sql_text.upper()
    assert "contract_date >=" in sql_text
    assert "contract_date <=" in sql_text


def test_inputs_fingerprint_changes_on_max_tx_date_and_expressway_counts() -> None:
    from main.services.heatmap_accessibility import _inputs_fingerprint

    config = load_heatmap_accessibility_config(_scoring_config())
    base_snapshot = {
        "property_anchor_count": 10,
        "property_anchor_updated_at": None,
        "train_point_count": 5,
        "train_points_updated_at": None,
        "bus_point_count": 5,
        "bus_points_updated_at": None,
        "facilities_point_count": 5,
        "facilities_points_updated_at": None,
        "facility_family_codes": ["transport"],
        "transaction_count_with_psf": 100,
        "transaction_max_contract_date": "2026-05-01T00:00:00",
        "expressway_line_count": 3,
        "expressway_line_updated_at": None,
        "expressway_segment_count": 12,
        "expressway_segment_updated_at": None,
    }
    fp_base = _inputs_fingerprint(as_of=date(2026, 6, 15), config=config, snapshot=base_snapshot)
    fp_newer_tx = _inputs_fingerprint(
        as_of=date(2026, 6, 15),
        config=config,
        snapshot={**base_snapshot, "transaction_max_contract_date": "2026-06-01T00:00:00"},
    )
    fp_more_roads = _inputs_fingerprint(
        as_of=date(2026, 6, 15),
        config=config,
        snapshot={**base_snapshot, "expressway_segment_count": 13},
    )
    assert fp_newer_tx != fp_base
    assert fp_more_roads != fp_base


def test_transactions_remaining_lease_years_expr_returns_null_for_unknown_lease() -> None:
    from sqlalchemy.dialects import postgresql

    from main.application.queries.transactions import (
        _remaining_lease_years_expr,
        transaction_metric_signal_expr,
    )

    expr = _remaining_lease_years_expr(reference_year=2026)
    sql = str(
        expr.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    sql_lower = sql.lower()
    # Must NOT wrap CASE in PostgreSQL greatest(1, CASE ...) which turns NULL into 1!
    assert sql_lower.lstrip().startswith("case when ")
    # Explicit freehold uses tenure ILIKE 'freehold%' / '999999 yrs%' or lease_total_years >= 500.
    assert "freehold%" in sql_lower
    assert "999999 yrs%" in sql_lower
    assert "lease_total_years >= 500" in sql_lower
    # Unknown lease (lease_total_years IS NULL without freehold) resolves to NULL, not 120.
    assert "when (transactions.lease_total_years is null) then cast(null as float)" in sql_lower
    # Sale PSF metric divides by the lease expression so unknown leases yield NULL (excluded).
    sale_psf_sql = str(
        transaction_metric_signal_expr(metric="psf", dataset="sale").compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    ).lower()
    assert "when (transactions.lease_total_years is null) then cast(null as float)" in sale_psf_sql
