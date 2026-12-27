"""Unit tests for shared heatmap filter semantics."""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path
from typing import TypedDict, cast

from main.heatmap.filter_semantics import (
    classify_property_class,
    load_heatmap_filter_semantics_spec,
    matches_contract_date_range,
    matches_room_count,
    matches_sqft_range,
    validate_heatmap_filter_ranges,
)


class PropertyClassGoldenCase(TypedDict):
    name: str
    property_type: str | None
    expected: str


class RoomCountGoldenCase(TypedDict):
    name: str
    property_type: str | None
    room_count: int
    expected: bool


class ContractDateRangeGoldenCase(TypedDict):
    name: str
    contract_date: str | None
    contract_date_from: str | None
    contract_date_to: str | None
    expected: bool


class SqftRangeGoldenCase(TypedDict):
    name: str
    size_sqft: float | None
    min: float | None
    max: float | None
    expected: bool


class HeatmapSemanticsGoldenFixture(TypedDict):
    contract_id: str
    schema_version: int
    property_class_cases: list[PropertyClassGoldenCase]
    room_count_cases: list[RoomCountGoldenCase]
    contract_date_range_cases: list[ContractDateRangeGoldenCase]
    sqft_range_cases: list[SqftRangeGoldenCase]

GOLDEN_FIXTURE_PATH = (
    Path(__file__).resolve().parent
    / "fixtures/heatmap_filter_semantics.golden.v1.json"
)


def _load_golden_fixture() -> HeatmapSemanticsGoldenFixture:
    return cast(
        HeatmapSemanticsGoldenFixture,
        json.loads(GOLDEN_FIXTURE_PATH.read_text(encoding="utf-8")),
    )


def _parse_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value is not None else None


def test_shared_heatmap_semantics_spec_loads() -> None:
    """Backend semantics load from the shared frontend/backed contract file."""
    spec = load_heatmap_filter_semantics_spec()
    assert spec["room_count_match_templates"]
    assert set(spec["property_class_match_terms"]) == {"private", "hdb", "landed"}


def test_versioned_golden_fixture_is_shared_contract() -> None:
    fixture = _load_golden_fixture()

    assert fixture["contract_id"] == "heatmap-filter-semantics-golden"
    assert fixture["schema_version"] == 1
    assert set(fixture) == {
        "contract_date_range_cases",
        "contract_id",
        "property_class_cases",
        "room_count_cases",
        "schema_version",
        "sqft_range_cases",
    }


def test_python_semantics_match_versioned_golden_fixture() -> None:
    fixture = _load_golden_fixture()

    for case in fixture["property_class_cases"]:
        assert classify_property_class(case["property_type"]) == case["expected"], case["name"]

    for case in fixture["room_count_cases"]:
        assert matches_room_count(
            case["property_type"], case["room_count"]
        ) is case["expected"], case["name"]

    for case in fixture["contract_date_range_cases"]:
        assert matches_contract_date_range(
            _parse_date(case["contract_date"]),
            _parse_date(case["contract_date_from"]),
            _parse_date(case["contract_date_to"]),
        ) is case["expected"], case["name"]

    for case in fixture["sqft_range_cases"]:
        assert matches_sqft_range(
            case["size_sqft"],
            case["min"],
            case["max"],
        ) is case["expected"], case["name"]


def test_sqft_filter_rejects_non_finite_records() -> None:
    for value in (math.nan, math.inf, -math.inf):
        assert matches_sqft_range(value, 700.0, 900.0) is False


def test_validate_heatmap_filter_ranges_matches_api_semantics() -> None:
    """Date and sqft range validation uses backend API-compatible details."""
    assert (
        validate_heatmap_filter_ranges(
            contract_date_from=date(2025, 2, 1),
            contract_date_to=date(2025, 2, 1),
            sqft_min=900.0,
            sqft_max=900.0,
        )
        is None
    )
    assert (
        validate_heatmap_filter_ranges(
            contract_date_from=date(2025, 3, 1),
            contract_date_to=date(2025, 2, 1),
            sqft_min=None,
            sqft_max=None,
        )
        == "contract_date_from must be on or before contract_date_to"
    )
    assert (
        validate_heatmap_filter_ranges(
            contract_date_from=None,
            contract_date_to=None,
            sqft_min=1000.0,
            sqft_max=900.0,
        )
        == "sqft_min must be less than or equal to sqft_max"
    )
