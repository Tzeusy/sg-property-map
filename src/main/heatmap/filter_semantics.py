"""Shared heatmap filter semantics used by backend and static frontend adapters."""

from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, TypedDict

from sqlalchemy import String, cast, func, not_, or_
from sqlalchemy.sql.elements import ColumnElement

PropertyClass = Literal["private", "hdb", "landed", "other"]


class HeatmapFilterSemanticsSpec(TypedDict):
    room_count_match_templates: list[str]
    property_class_match_terms: dict[str, list[str]]


_SEMANTICS_SPEC_PATH = Path(__file__).resolve().with_name("filter_semantics.shared.json")


@lru_cache(maxsize=1)
def load_heatmap_filter_semantics_spec() -> HeatmapFilterSemanticsSpec:
    """Load the shared heatmap filter semantics spec."""
    with _SEMANTICS_SPEC_PATH.open("r", encoding="utf-8") as spec_file:
        payload = json.load(spec_file)
    return HeatmapFilterSemanticsSpec(**payload)


def _normalized_value(raw_value: str | None) -> str:
    return (raw_value or "").strip().lower()


def _property_class_match_terms() -> dict[str, list[str]]:
    spec = load_heatmap_filter_semantics_spec()
    return spec["property_class_match_terms"]


def _room_count_match_templates() -> tuple[str, ...]:
    spec = load_heatmap_filter_semantics_spec()
    return tuple(spec["room_count_match_templates"])


def room_count_match_tokens(room_count: int) -> tuple[str, ...]:
    """Return normalized room-count match tokens for a specific room value."""
    return tuple(
        template.format(room_count=room_count)
        for template in _room_count_match_templates()
    )


def classify_property_class(
    property_type: str | None,
    housing_segment: str | None = None,
) -> PropertyClass:
    """Classify property_type text into coarse deterministic property class buckets.

    When *housing_segment* is ``"hdb"``, the transaction is classified as
    HDB regardless of property_type text (handles HDB rental records
    where property_type is ``"rent"``).
    """
    if housing_segment == "hdb":
        return "hdb"

    lowered = _normalized_value(property_type)
    if not lowered:
        return "other"

    terms = _property_class_match_terms()
    for private_term in terms["private"]:
        if private_term in lowered:
            return "private"
    for hdb_term in terms["hdb"]:
        if hdb_term in lowered:
            return "hdb"
    for landed_term in terms["landed"]:
        if landed_term in lowered:
            return "landed"
    return "other"


def matches_property_class(
    property_type: str | None,
    property_class: PropertyClass,
) -> bool:
    """Return True when property_type matches the requested property class bucket."""
    return classify_property_class(property_type) == property_class


def matches_room_count(property_type: str | None, room_count: int) -> bool:
    """Return deterministic room-count text matching behavior."""
    lowered = _normalized_value(property_type)
    if not lowered:
        return False
    return any(token in lowered for token in room_count_match_tokens(room_count))


def matches_contract_date_range(
    contract_date_value: date | None,
    contract_date_from: date | None,
    contract_date_to: date | None,
) -> bool:
    """Return True for inclusive contract-date range semantics."""
    if contract_date_value is None:
        return False
    if contract_date_from is not None and contract_date_value < contract_date_from:
        return False
    return not (
        contract_date_to is not None and contract_date_value > contract_date_to
    )


def matches_sqft_range(
    size_sqft: float | None,
    sqft_min: float | None,
    sqft_max: float | None,
) -> bool:
    """Return True for inclusive whole-square-foot range semantics.

    PostgreSQL heatmap queries round the stored sqm-derived float before applying
    user-entered bounds. Mirror its finite ``ROUND(..., 0)`` behavior, including
    ties away from zero, so Python parity checks and the static TypeScript adapter
    consume the same contract. Non-finite records fail closed.
    """
    if size_sqft is None or not math.isfinite(size_sqft):
        return False
    rounded_size_sqft = (
        math.floor(size_sqft + 0.5)
        if size_sqft >= 0
        else math.ceil(size_sqft - 0.5)
    )
    if sqft_min is not None and rounded_size_sqft < sqft_min:
        return False
    return not (sqft_max is not None and rounded_size_sqft > sqft_max)


def validate_heatmap_filter_ranges(
    contract_date_from: date | None,
    contract_date_to: date | None,
    sqft_min: float | None,
    sqft_max: float | None,
) -> str | None:
    """Validate inclusive range filters and return API-compatible error details."""
    if contract_date_from and contract_date_to and contract_date_from > contract_date_to:
        return "contract_date_from must be on or before contract_date_to"
    if sqft_min is not None and sqft_max is not None and sqft_min > sqft_max:
        return "sqft_min must be less than or equal to sqft_max"
    return None


def property_class_sql_clause(
    property_type_column: ColumnElement[str | None],
    property_class: PropertyClass,
    housing_segment_column: ColumnElement[str | None] | None = None,
) -> ColumnElement[bool]:
    """Build SQL clause for deterministic property-class matching semantics.

    When *housing_segment_column* is provided, HDB rental transactions
    (``property_type='rent'``, ``housing_segment='hdb'``) are correctly
    classified as HDB even though their ``property_type`` text alone
    would not match.
    """
    lowered = cast(func.lower(property_type_column), String)
    terms = _property_class_match_terms()

    private_clause = or_(*[lowered.like(f"%{term}%") for term in terms["private"]])
    hdb_clause = or_(*[lowered.like(f"%{term}%") for term in terms["hdb"]])
    landed_clause = or_(*[lowered.like(f"%{term}%") for term in terms["landed"]])

    # HDB rental transactions carry property_type='rent' (no HDB keyword)
    # but housing_segment='hdb'.  Incorporate that signal when available.
    if housing_segment_column is not None:
        segment_is_hdb = housing_segment_column == "hdb"
        hdb_clause = or_(hdb_clause, segment_is_hdb)

    if property_class == "private":
        return private_clause
    if property_class == "hdb":
        return hdb_clause
    if property_class == "landed":
        return landed_clause
    return not_(or_(private_clause, hdb_clause, landed_clause))


def room_count_sql_clause(
    property_type_column: ColumnElement[str | None],
    room_count: int,
) -> ColumnElement[bool]:
    """Build SQL clause for deterministic room-count matching semantics."""
    lowered = cast(func.lower(property_type_column), String)
    return or_(
        *[
            lowered.like(f"%{token}%")
            for token in room_count_match_tokens(room_count)
        ]
    )
