from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
import yaml

from main.services.neighborhood_scoring import (
    _DEFAULT_FAMILY_WEIGHTS,
    _DEFAULT_TYPE_WEIGHTS,
    AmenityCandidate,
    build_canonical_amenity_query,
    is_active_for_as_of,
    load_neighborhood_amenity_scoring_config,
    score_canonical_amenity_candidates,
)

_SCORING_YAML_PATH = Path(__file__).resolve().parents[2] / "config" / "scoring.yaml"


def _base_scoring_config() -> dict[str, object]:
    return {
        "neighborhood_amenity_scoring": {
            "default_mode": "operational_only",
            "modes": {
                "operational_only": {"include_construction": False},
                "include_construction": {"include_construction": True},
            },
            "family_weights": {
                "transport": 1.0,
                "food_retail": 1.0,
            },
            "type_weights": {
                "train_station": 1.0,
                "bus_stop": 1.0,
                "hawker_centre": 1.0,
                "supermarket": 1.0,
                "shopping_mall": 1.0,
            },
            "max_count_by_type": {
                "train_station": 3,
                "bus_stop": 3,
                "hawker_centre": 3,
                "supermarket": 3,
                "shopping_mall": 3,
            },
            "radius_m_by_type": {
                "train_station": 1000,
                "bus_stop": 1000,
                "hawker_centre": 1000,
                "supermarket": 1000,
                "shopping_mall": 1000,
            },
            "diminishing_returns_by_type": {
                "train_station": 1.0,
                "bus_stop": 1.0,
                "hawker_centre": 1.0,
                "supermarket": 1.0,
                "shopping_mall": 1.0,
            },
        }
    }


def test_build_query_uses_canonical_amenity_tables_only() -> None:
    stmt = build_canonical_amenity_query(
        listing_lat=1.285,
        listing_lon=103.851,
        as_of=date(2026, 2, 1),
        facility_types=("train_station", "bus_stop"),
        visible_statuses=("operational",),
        max_radius_m=1200.0,
    )
    sql = str(stmt.compile(compile_kwargs={"literal_binds": True}))

    assert "amenities" in sql
    assert "facility_types" in sql
    assert "amenity_source_refs" not in sql
    assert "effective_from" in sql
    assert "effective_to" in sql


def test_score_canonical_amenities_respects_family_type_weights() -> None:
    scoring_config: dict[str, object] = {
        "neighborhood_amenity_scoring": {
            "default_mode": "operational_only",
            "modes": {
                "operational_only": {"include_construction": False},
                "include_construction": {"include_construction": True},
            },
            "family_weights": {
                "transport": 2.0,
                "food_retail": 1.0,
            },
            "type_weights": {
                "train_station": 1.0,
                "bus_stop": 0.5,
                "hawker_centre": 1.0,
                "supermarket": 0.0,
                "shopping_mall": 0.0,
            },
            "max_count_by_type": {
                "train_station": 1,
                "bus_stop": 2,
                "hawker_centre": 1,
                "supermarket": 1,
                "shopping_mall": 1,
            },
            "radius_m_by_type": {
                "train_station": 1000,
                "bus_stop": 1000,
                "hawker_centre": 1000,
                "supermarket": 1000,
                "shopping_mall": 1000,
            },
            "diminishing_returns_by_type": {
                "train_station": 1.0,
                "bus_stop": 0.5,
                "hawker_centre": 1.0,
                "supermarket": 1.0,
                "shopping_mall": 1.0,
            },
        }
    }

    config = load_neighborhood_amenity_scoring_config(scoring_config)
    candidates = [
        AmenityCandidate(
            amenity_id="train-1",
            facility_type="train_station",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
        AmenityCandidate(
            amenity_id="bus-1",
            facility_type="bus_stop",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
        AmenityCandidate(
            amenity_id="bus-2",
            facility_type="bus_stop",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=200.0,
        ),
        AmenityCandidate(
            amenity_id="hawker-1",
            facility_type="hawker_centre",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
    ]

    result = score_canonical_amenity_candidates(
        candidates,
        as_of=date(2026, 2, 1),
        config=config,
    )

    assert result.type_scores["train_station"] == pytest.approx(1.8)
    assert result.type_scores["bus_stop"] == pytest.approx(1.3)
    assert result.type_scores["hawker_centre"] == pytest.approx(0.9)
    assert result.family_scores["transport"] == pytest.approx(3.1)
    assert result.family_scores["food_retail"] == pytest.approx(0.9)
    assert result.total_score == pytest.approx(4.0)


def test_scoring_mode_controls_visible_statuses_and_as_of_params() -> None:
    scoring_config = _base_scoring_config()
    as_of = date(2026, 2, 1)
    operational_config = load_neighborhood_amenity_scoring_config(
        scoring_config,
        mode="operational_only",
    )
    include_config = load_neighborhood_amenity_scoring_config(
        scoring_config,
        mode="include_construction",
    )

    operational_stmt = build_canonical_amenity_query(
        listing_lat=1.2850,
        listing_lon=103.8510,
        as_of=as_of,
        facility_types=("train_station", "bus_stop"),
        visible_statuses=operational_config.visible_statuses,
        max_radius_m=1200.0,
    )
    include_stmt = build_canonical_amenity_query(
        listing_lat=1.2850,
        listing_lon=103.8510,
        as_of=as_of,
        facility_types=("train_station", "bus_stop"),
        visible_statuses=include_config.visible_statuses,
        max_radius_m=1200.0,
    )

    operational_params = operational_stmt.compile().params
    include_params = include_stmt.compile().params

    assert tuple(operational_config.visible_statuses) == ("operational",)
    assert set(include_config.visible_statuses) == {
        "operational",
        "under_construction",
        "planned",
    }
    assert operational_params["effective_from_1"] == as_of
    assert operational_params["effective_to_1"] == as_of
    assert include_params["effective_from_1"] == as_of
    assert include_params["effective_to_1"] == as_of


def test_active_window_includes_and_excludes_expected_dates() -> None:
    as_of = date(2026, 2, 1)

    assert is_active_for_as_of(
        effective_from=date(2020, 1, 1),
        effective_to=None,
        as_of=as_of,
    )
    assert is_active_for_as_of(
        effective_from=date(2026, 2, 1),
        effective_to=date(2026, 3, 1),
        as_of=as_of,
    )
    assert not is_active_for_as_of(
        effective_from=date(2026, 2, 2),
        effective_to=None,
        as_of=as_of,
    )
    assert not is_active_for_as_of(
        effective_from=date(2020, 1, 1),
        effective_to=date(2026, 2, 1),
        as_of=as_of,
    )


def test_scoring_yaml_has_neighborhood_amenity_scoring_section() -> None:
    """config/scoring.yaml must contain a valid neighborhood_amenity_scoring section."""
    with open(_SCORING_YAML_PATH) as f:
        config = yaml.safe_load(f)

    assert "neighborhood_amenity_scoring" in config, (
        "scoring.yaml is missing the neighborhood_amenity_scoring section"
    )
    section = config["neighborhood_amenity_scoring"]
    assert "default_mode" in section
    assert "modes" in section
    assert "family_weights" in section
    assert "type_weights" in section
    assert "max_count_by_type" in section
    assert "radius_m_by_type" in section
    assert "diminishing_returns_by_type" in section


def test_load_scoring_config_from_yaml_uses_file_weights() -> None:
    """load_neighborhood_amenity_scoring_config reads weights from config/scoring.yaml."""
    with open(_SCORING_YAML_PATH) as f:
        full_config = yaml.safe_load(f)

    config = load_neighborhood_amenity_scoring_config(full_config)
    yaml_section = full_config["neighborhood_amenity_scoring"]

    for family, expected_weight in yaml_section["family_weights"].items():
        assert config.family_weights.get(family) == pytest.approx(float(expected_weight)), (
            f"family_weights[{family!r}] mismatch between yaml and loaded config"
        )

    for facility_type, expected_weight in yaml_section["type_weights"].items():
        assert config.type_weights.get(facility_type) == pytest.approx(
            float(expected_weight)
        ), f"type_weights[{facility_type!r}] mismatch between yaml and loaded config"


def test_load_scoring_config_defaults_when_section_missing() -> None:
    """load_neighborhood_amenity_scoring_config falls back to defaults on empty config."""
    config = load_neighborhood_amenity_scoring_config({})
    assert config.family_weights == _DEFAULT_FAMILY_WEIGHTS
    assert config.type_weights == _DEFAULT_TYPE_WEIGHTS
    assert config.mode == "operational_only"
    assert "operational" in config.visible_statuses


def test_diminishing_returns_reduces_score_for_ranked_candidates() -> None:
    """Multiple nearby amenities of the same type produce diminishing scores."""
    scoring_config: dict[str, object] = {
        "neighborhood_amenity_scoring": {
            "default_mode": "operational_only",
            "modes": {"operational_only": {"include_construction": False}},
            "family_weights": {"transport": 1.0, "food_retail": 1.0},
            "type_weights": {"train_station": 1.0, "bus_stop": 1.0, "hawker_centre": 1.0,
                             "supermarket": 1.0, "shopping_mall": 1.0},
            "max_count_by_type": {"train_station": 3, "bus_stop": 3, "hawker_centre": 3,
                                   "supermarket": 3, "shopping_mall": 3},
            "radius_m_by_type": {"train_station": 1000, "bus_stop": 1000, "hawker_centre": 1000,
                                  "supermarket": 1000, "shopping_mall": 1000},
            "diminishing_returns_by_type": {
                "train_station": 0.5,  # Second station earns 50% of first.
                "bus_stop": 1.0,
                "hawker_centre": 1.0,
                "supermarket": 1.0,
                "shopping_mall": 1.0,
            },
        }
    }
    config = load_neighborhood_amenity_scoring_config(scoring_config)
    radius = config.radius_m_by_type["train_station"]

    candidates = [
        AmenityCandidate(
            amenity_id="train-1",
            facility_type="train_station",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,  # proximity = 1 - 100/1000 = 0.9
        ),
        AmenityCandidate(
            amenity_id="train-2",
            facility_type="train_station",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=200.0,  # proximity = 0.8, diminished by 0.5 -> 0.4
        ),
    ]

    result = score_canonical_amenity_candidates(
        candidates,
        as_of=date(2026, 2, 1),
        config=config,
    )

    # Rank 1 contribution: family=1.0, type=1.0, proximity=0.9, diminish=1.0
    first_score = 1.0 * 1.0 * (1.0 - 100.0 / radius) * (0.5**0)
    # Rank 2 contribution: family=1.0, type=1.0, proximity=0.8, diminish=0.5
    second_score = 1.0 * 1.0 * (1.0 - 200.0 / radius) * (0.5**1)

    assert result.type_scores["train_station"] == pytest.approx(first_score + second_score)

    contributions_by_rank = sorted(result.contributions, key=lambda c: c.rank_within_type)
    assert contributions_by_rank[0].score == pytest.approx(first_score)
    assert contributions_by_rank[1].score == pytest.approx(second_score)


def test_zero_type_weight_excludes_type_from_score() -> None:
    """A type_weight of 0 for a facility type means it contributes zero to the score."""
    scoring_config: dict[str, object] = {
        "neighborhood_amenity_scoring": {
            "default_mode": "operational_only",
            "modes": {"operational_only": {"include_construction": False}},
            "family_weights": {"transport": 1.0, "food_retail": 1.0},
            "type_weights": {
                "train_station": 1.0,
                "bus_stop": 0.0,   # excluded
                "hawker_centre": 1.0,
                "supermarket": 0.0,  # excluded
                "shopping_mall": 1.0,
            },
            "max_count_by_type": {"train_station": 3, "bus_stop": 3, "hawker_centre": 3,
                                   "supermarket": 3, "shopping_mall": 3},
            "radius_m_by_type": {"train_station": 1000, "bus_stop": 1000, "hawker_centre": 1000,
                                  "supermarket": 1000, "shopping_mall": 1000},
            "diminishing_returns_by_type": {"train_station": 1.0, "bus_stop": 1.0,
                                             "hawker_centre": 1.0, "supermarket": 1.0,
                                             "shopping_mall": 1.0},
        }
    }
    config = load_neighborhood_amenity_scoring_config(scoring_config)
    candidates = [
        AmenityCandidate(
            amenity_id="bus-excluded",
            facility_type="bus_stop",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
        AmenityCandidate(
            amenity_id="train-included",
            facility_type="train_station",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
    ]
    result = score_canonical_amenity_candidates(
        candidates,
        as_of=date(2026, 2, 1),
        config=config,
    )
    # bus_stop is excluded (weight=0) from fetch, so only train_station contributes.
    assert result.type_scores["bus_stop"] == 0.0
    assert result.type_scores["train_station"] > 0.0
    # Exactly one contribution (train_station only).
    assert len(result.contributions) == 1
    assert result.contributions[0].facility_type == "train_station"


def test_max_count_limits_contribution_count() -> None:
    """max_count_by_type caps the number of contributing amenities per type."""
    scoring_config: dict[str, object] = {
        "neighborhood_amenity_scoring": {
            "default_mode": "operational_only",
            "modes": {"operational_only": {"include_construction": False}},
            "family_weights": {"transport": 1.0, "food_retail": 1.0},
            "type_weights": {"train_station": 1.0, "bus_stop": 1.0, "hawker_centre": 1.0,
                             "supermarket": 1.0, "shopping_mall": 1.0},
            "max_count_by_type": {
                "bus_stop": 2,  # Only 2 bus stops can contribute.
                "train_station": 3,
                "hawker_centre": 3,
                "supermarket": 3,
                "shopping_mall": 3,
            },
            "radius_m_by_type": {"train_station": 1000, "bus_stop": 1000, "hawker_centre": 1000,
                                  "supermarket": 1000, "shopping_mall": 1000},
            "diminishing_returns_by_type": {"train_station": 1.0, "bus_stop": 1.0,
                                             "hawker_centre": 1.0, "supermarket": 1.0,
                                             "shopping_mall": 1.0},
        }
    }
    config = load_neighborhood_amenity_scoring_config(scoring_config)
    # Seed 5 bus stops within radius.
    candidates = [
        AmenityCandidate(
            amenity_id=f"bus-{i}",
            facility_type="bus_stop",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=float(50 + i * 30),
        )
        for i in range(5)
    ]
    result = score_canonical_amenity_candidates(
        candidates,
        as_of=date(2026, 2, 1),
        config=config,
    )
    bus_contribs = [c for c in result.contributions if c.facility_type == "bus_stop"]
    assert len(bus_contribs) == 2  # capped at max_count=2
    assert bus_contribs[0].rank_within_type == 1
    assert bus_contribs[1].rank_within_type == 2


def test_contribution_ranking_orders_by_ascending_distance() -> None:
    """Contributions within a type are ranked by closest distance first."""
    config = load_neighborhood_amenity_scoring_config(_base_scoring_config())
    candidates = [
        AmenityCandidate(
            amenity_id="hawker-far",
            facility_type="hawker_centre",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=800.0,
        ),
        AmenityCandidate(
            amenity_id="hawker-close",
            facility_type="hawker_centre",
            status="operational",
            lat=1.285,
            lon=103.851,
            distance_m=100.0,
        ),
    ]
    result = score_canonical_amenity_candidates(
        candidates,
        as_of=date(2026, 2, 1),
        config=config,
    )
    hawker_contribs = sorted(
        [c for c in result.contributions if c.facility_type == "hawker_centre"],
        key=lambda c: c.rank_within_type,
    )
    assert hawker_contribs[0].amenity_id == "hawker-close"
    assert hawker_contribs[0].rank_within_type == 1
    assert hawker_contribs[1].amenity_id == "hawker-far"
    assert hawker_contribs[1].rank_within_type == 2


def test_score_result_as_of_and_mode_fields() -> None:
    """AmenityScoreResult.as_of and .mode match the config's resolved values."""
    as_of = date(2026, 3, 15)
    config = load_neighborhood_amenity_scoring_config(
        _base_scoring_config(),
        mode="include_construction",
    )
    result = score_canonical_amenity_candidates([], as_of=as_of, config=config)
    assert result.as_of == as_of
    assert result.mode == "include_construction"
    assert result.total_score == 0.0
