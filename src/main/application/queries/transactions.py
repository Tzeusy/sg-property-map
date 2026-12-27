"""Framework-neutral statistics and transaction application queries."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Literal
from typing import cast as typing_cast

from pydantic import BaseModel, ConfigDict
from sqlalchemy import (
    Float,
    Integer,
    Numeric,
    String,
    and_,
    asc,
    case,
    cast,
    desc,
    func,
    literal,
    or_,
    select,
    text,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import ColumnElement

from main.application.contracts.property import CanonicalPropertyResponse
from main.application.queries.errors import (
    ApplicationQueryUnavailableError,
    ApplicationQueryValidationError,
)
from main.application.queries.observability import (
    INTERNAL_QUERY_CONTEXT,
    ApplicationQueryContext,
    observed_application_query,
)
from main.config.settings import Settings
from main.heatmap.filter_semantics import (
    property_class_sql_clause,
    room_count_sql_clause,
    validate_heatmap_filter_ranges,
)
from main.models.geodata import FacilityFamily
from main.models.heatmap_accessibility import (
    HeatmapAccessibilityRun,
    HeatmapAccessibilityScore,
)
from main.models.listing import Listing
from main.models.property import Property
from main.models.requirement_listing import RequirementListing
from main.models.transaction import Transaction
from main.services.accessibility_weight_profiles import (
    resolve_weights,
)
from main.services.heatmap_accessibility import load_latest_accessibility_scores

# ---------------------------------------------------------------------------
# Pydantic response schemas
# ---------------------------------------------------------------------------


class SummaryResponse(BaseModel):
    total_listings: int
    total_complete: int
    total_deals: int
    listings_by_project: dict[str, int]
    avg_psf_by_project: dict[str, float | None]


class TransactionResponse(BaseModel):
    id: int
    property_id: int | None = None
    canonical_property: CanonicalPropertyResponse | None = None
    project: str
    address: str | None
    size_sqft: float | None
    property_type: str
    price_sgd: float | None
    rent_sgd: float | None
    psf: float | None
    contract_date: datetime | None
    tenure: str | None
    floor_level: str | None
    district: str | None
    source: str
    fetched_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaginatedTransactionsResponse(BaseModel):
    items: list[TransactionResponse]
    page: int
    per_page: int
    total: int


PropertyClass = Literal["private", "hdb", "landed", "other"]
TransactionDataset = Literal["sale", "rental", "all"]
TransactionSegment = Literal["all", "hdb", "private"]
HeatmapMetric = Literal["psf", "price", "accessibility"]


class TransactionHeatmapPointResponse(BaseModel):
    project: str
    lat: float
    lon: float
    psf_signal: float
    transaction_count: int


class TransactionHeatmapUnresolvedProjectResponse(BaseModel):
    project: str
    transaction_count: int


class TransactionHeatmapDiagnosticsResponse(BaseModel):
    filtered_transactions: int
    filtered_transactions_with_psf: int
    resolved_transactions: int
    unresolved_transactions: int
    resolved_verified_transactions: int
    resolved_inferred_transactions: int
    resolved_unresolved_status_transactions: int
    unresolved_missing_property_transactions: int
    unresolved_missing_coordinates_transactions: int
    resolved_project_keys: int
    unresolved_project_keys: int
    unresolved_project_samples: list[TransactionHeatmapUnresolvedProjectResponse]


class TransactionHeatmapScaleResponse(BaseModel):
    min_psf: float
    lower_psf: float
    mid_psf: float
    upper_psf: float
    max_psf: float
    min_count: int
    median_count: float
    max_count: int


class TransactionHeatmapAccessibilityMetadataResponse(BaseModel):
    run_id: int
    as_of: date
    inputs_fingerprint: str
    weights: dict[str, float]
    radius_m: dict[str, float]
    profile: str | None = None


class TransactionHeatmapMetricMetadataResponse(BaseModel):
    metric: HeatmapMetric
    unit: Literal["psf", "sgd", "score"]
    signal_key: Literal["psf_signal", "price_signal", "accessibility_score"]
    price_dataset: Literal["sale", "rental"] | None = None
    accessibility: TransactionHeatmapAccessibilityMetadataResponse | None = None


class TransactionHeatmapResponse(BaseModel):
    items: list[TransactionHeatmapPointResponse]
    total: int
    zoom: int
    grid_size_deg: float
    max_points: int
    metric_metadata: TransactionHeatmapMetricMetadataResponse
    scale: TransactionHeatmapScaleResponse | None
    diagnostics: TransactionHeatmapDiagnosticsResponse


@dataclass(frozen=True)
class HeatmapViewportBounds:
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float


def _validate_heatmap_filters(
    contract_date_from: date | None,
    contract_date_to: date | None,
    sqft_min: float | None,
    sqft_max: float | None,
) -> None:
    """Raise explicit validation errors for invalid filter ranges."""
    validation_error = validate_heatmap_filter_ranges(
        contract_date_from=contract_date_from,
        contract_date_to=contract_date_to,
        sqft_min=sqft_min,
        sqft_max=sqft_max,
    )
    if validation_error is not None:
        raise ApplicationQueryValidationError(validation_error)


def _resolve_heatmap_viewport(
    min_lat: float | None,
    max_lat: float | None,
    min_lon: float | None,
    max_lon: float | None,
    grid_size_deg: float,
) -> HeatmapViewportBounds | None:
    bounds = (min_lat, max_lat, min_lon, max_lon)
    if all(value is None for value in bounds):
        return None
    if any(value is None for value in bounds):
        raise ApplicationQueryValidationError(
            "min_lat, max_lat, min_lon, and max_lon must be provided together"
        )

    assert min_lat is not None
    assert max_lat is not None
    assert min_lon is not None
    assert max_lon is not None

    if min_lat > max_lat:
        raise ApplicationQueryValidationError("min_lat must be less than or equal to max_lat")
    if min_lon > max_lon:
        raise ApplicationQueryValidationError("min_lon must be less than or equal to max_lon")

    safe_min_lat = float(min_lat)
    safe_max_lat = float(max_lat)
    safe_min_lon = float(min_lon)
    safe_max_lon = float(max_lon)

    lat_span = safe_max_lat - safe_min_lat
    lon_span = safe_max_lon - safe_min_lon
    lat_padding = max(grid_size_deg * 2, lat_span * 0.2)
    lon_padding = max(grid_size_deg * 2, lon_span * 0.2)

    return HeatmapViewportBounds(
        min_lat=safe_min_lat - lat_padding,
        max_lat=safe_max_lat + lat_padding,
        min_lon=safe_min_lon - lon_padding,
        max_lon=safe_max_lon + lon_padding,
    )


def _canonical_project_key_expr(value: object) -> ColumnElement[str]:
    """Build a stable project-key expression for cross-source name matching."""
    return cast(
        func.regexp_replace(
            func.lower(func.trim(value)),
            r"[^a-z0-9]+",
            "",
            "g",
        ),
        String,
    )


def _canonical_display_project_expr(
    project_value: object,
    canonical_name_value: object,
) -> ColumnElement[str]:
    """Return canonical display identity with raw project fallback."""
    return cast(
        func.coalesce(
            func.nullif(func.trim(canonical_name_value), ""),
            project_value,
        ),
        String,
    )


def _build_transaction_response(transaction: Transaction) -> TransactionResponse:
    """Build a transaction payload with canonical project identity when linked."""
    payload = TransactionResponse.model_validate(transaction).model_dump()
    canonical_property = transaction.canonical_property
    if canonical_property is not None:
        canonical_name = canonical_property.canonical_name.strip()
        if canonical_name:
            payload["project"] = canonical_name
    return TransactionResponse(**payload)


def _heatmap_grid_size_deg(zoom: int) -> float:
    """Return the backend aggregation cell size for a given map zoom."""
    if zoom <= 9:
        return 0.02
    if zoom <= 11:
        return 0.01
    if zoom <= 13:
        return 0.005
    if zoom <= 15:
        return 0.0025
    return 0.001


def _build_weighted_accessibility_signal_expr(
    normalized_weights: dict[str, float],
) -> ColumnElement[float]:
    """Build a SQL expression for weighted accessibility score from family_signals JSON column.

    Weights should be normalized (sum to 1.0). Each key is a FacilityFamily code that
    must exist as a key in the family_signals JSON column.
    """
    if not normalized_weights:
        return cast(literal(0.0), Float)

    # Extract each family signal from the family_signals JSON column.
    # family_signals[code].as_float() compiles to CAST(family_signals ->> 'code' AS FLOAT).
    # Rows with family_signals = NULL produce NULL per code, which sum() propagates as NULL —
    # those rows are excluded downstream by the metric_signal IS NOT NULL filter.
    terms = []
    for code, weight in normalized_weights.items():
        json_val = HeatmapAccessibilityScore.family_signals[code].as_float()
        terms.append(json_val * float(weight))

    if not terms:
        return cast(literal(0.0), Float)

    # Sum all weighted terms.
    result: ColumnElement[float] = terms[0]
    for term in terms[1:]:
        result = result + term

    return result


async def _load_known_family_codes(session: AsyncSession) -> set[str]:
    """Return the set of FacilityFamily codes currently registered in the database.

    Used to gate which user-supplied weight keys are recognized when computing
    dynamic weighted heatmap scores. New families added to the DB are automatically
    picked up on the next request.
    """
    rows = (await session.execute(select(FacilityFamily.code))).scalars().all()
    codes = {str(c) for c in rows}
    if codes:
        return codes

    # Fallback bootstrap for environments where FacilityFamily reference data is
    # absent but accessibility precompute rows already contain family_signals.
    score_rows = (
        await session.execute(
            select(HeatmapAccessibilityScore.family_signals)
            .where(HeatmapAccessibilityScore.family_signals.is_not(None))
            .order_by(HeatmapAccessibilityScore.id.asc())
            .limit(500)
        )
    ).all()
    inferred_codes: set[str] = set()
    for row in score_rows:
        raw = row.family_signals
        if isinstance(raw, dict):
            inferred_codes.update(str(code) for code in raw)
    return inferred_codes


@observed_application_query(
    "summary",
    transaction_owner="caller",
    parameter_name=None,
    row_count=lambda result: result.total_listings,
)
async def query_summary(
    session: AsyncSession,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> SummaryResponse:
    """Return aggregate stats across all listings."""
    # Total listings
    total_result = await session.execute(select(func.count(Listing.id)))
    total_listings = total_result.scalar_one()

    # Total complete listings
    complete_result = await session.execute(
        select(func.count(Listing.id)).where(Listing.is_complete.is_(True))
    )
    total_complete = complete_result.scalar_one()

    # Total deals (distinct listings flagged as deals)
    deals_result = await session.execute(
        select(func.count(func.distinct(RequirementListing.listing_id))).where(
            RequirementListing.is_deal.is_(True)
        )
    )
    total_deals = deals_result.scalar_one()

    # Listings by project
    by_project_result = await session.execute(
        select(Listing.project, func.count(Listing.id)).group_by(Listing.project)
    )
    listings_by_project = {row[0]: row[1] for row in by_project_result.all()}

    # Average PSF by project (only for listings with non-null PSF)
    avg_psf_result = await session.execute(
        select(Listing.project, func.avg(Listing.psf))
        .where(Listing.psf.is_not(None))
        .group_by(Listing.project)
    )
    avg_psf_by_project: dict[str, float | None] = {
        row[0]: round(float(row[1]), 2) if row[1] is not None else None
        for row in avg_psf_result.all()
    }

    return SummaryResponse(
        total_listings=total_listings,
        total_complete=total_complete,
        total_deals=total_deals,
        listings_by_project=listings_by_project,
        avg_psf_by_project=avg_psf_by_project,
    )


_TRANSACTION_SORT_COLUMNS = {
    "project": Transaction.project,
    "address": Transaction.address,
    "property_type": Transaction.property_type,
    "size_sqft": Transaction.size_sqft,
    "price_sgd": Transaction.price_sgd,
    "rent_sgd": Transaction.rent_sgd,
    "psf": Transaction.psf,
    "contract_date": Transaction.contract_date,
    "tenure": Transaction.tenure,
    "floor_level": Transaction.floor_level,
    "district": Transaction.district,
}


def _dataset_clause(dataset: TransactionDataset) -> ColumnElement[bool]:
    """Return SQL clause matching the selected transaction dataset."""
    if dataset == "sale":
        return Transaction.price_sgd.is_not(None)
    if dataset == "rental":
        return Transaction.rent_sgd.is_not(None)
    return or_(Transaction.price_sgd.is_not(None), Transaction.rent_sgd.is_not(None))


def _segment_clause(segment: TransactionSegment) -> ColumnElement[bool]:
    """Return SQL clause matching segment-aware transaction scope."""
    if segment == "hdb":
        return Transaction.housing_segment == "hdb"
    if segment == "private":
        return or_(
            Transaction.housing_segment.is_(None),
            Transaction.housing_segment != "hdb",
        )
    return or_(
        Transaction.housing_segment.is_(None),
        Transaction.housing_segment.is_not(None),
    )


_FREEHOLD_EQUIVALENT_YEARS = 120


def _remaining_lease_years_expr(
    *,
    reference_year: int | None = None,
) -> ColumnElement[float | None]:
    """SQL expression for remaining lease years on a Transaction row.

    Mirrors :func:`heatmap_accessibility._remaining_lease_years`:
    - Explicit freehold (``tenure`` starting with ``Freehold`` or ``999999 yrs``,
      or ``lease_total_years >= 500``) → 120.0
    - Unknown lease (``lease_total_years IS NULL`` without freehold evidence) → NULL
    - Leasehold with known commence year → max(1.0, total - (reference_year - commence))
    - Leasehold without commence year → max(1.0, total)

    Note: ``GREATEST(1.0, ...)`` is applied per leasehold branch rather than wrapping
    the ``CASE`` because PostgreSQL's ``GREATEST(1.0, NULL)`` returns ``1.0``, not ``NULL``.
    """
    current_year = reference_year if reference_year is not None else date.today().year
    explicit_freehold = or_(
        Transaction.lease_total_years >= 500,
        Transaction.tenure.ilike("freehold%"),
        Transaction.tenure.ilike("999999 yrs%"),
    )
    return case(
        (
            explicit_freehold,
            cast(literal(_FREEHOLD_EQUIVALENT_YEARS), Float),
        ),
        (
            Transaction.lease_total_years.is_(None),
            cast(literal(None), Float),
        ),
        (
            Transaction.lease_commence_year.is_(None),
            func.greatest(literal(1.0), cast(Transaction.lease_total_years, Float)),
        ),
        else_=func.greatest(
            literal(1.0),
            cast(Transaction.lease_total_years, Float)
            - (literal(float(current_year)) - cast(Transaction.lease_commence_year, Float)),
        ),
    )


def transaction_metric_signal_expr(
    *,
    metric: HeatmapMetric,
    dataset: TransactionDataset,
) -> ColumnElement[float | None]:
    """Resolve metric signal column for transaction-backed heatmaps.

    For sale transactions, PSF and price signals are normalized by remaining
    lease years so that short-lease and freehold properties are comparable.
    Rental transactions are not normalized (rent is already per-period).
    """
    if metric == "psf":
        raw = cast(Transaction.psf, Float)
        if dataset == "sale":
            return raw / _remaining_lease_years_expr()
        return raw
    if metric == "price":
        if dataset == "sale":
            return cast(Transaction.price_sgd, Float) / _remaining_lease_years_expr()
        if dataset == "rental":
            return cast(Transaction.rent_sgd, Float)
        raise ApplicationQueryValidationError(
            "metric=price requires dataset=sale or dataset=rental"
        )
    raise ValueError("accessibility metric does not map directly to transaction columns")


def _empty_heatmap_diagnostics() -> TransactionHeatmapDiagnosticsResponse:
    return TransactionHeatmapDiagnosticsResponse(
        filtered_transactions=0,
        filtered_transactions_with_psf=0,
        resolved_transactions=0,
        unresolved_transactions=0,
        resolved_verified_transactions=0,
        resolved_inferred_transactions=0,
        resolved_unresolved_status_transactions=0,
        unresolved_missing_property_transactions=0,
        unresolved_missing_coordinates_transactions=0,
        resolved_project_keys=0,
        unresolved_project_keys=0,
        unresolved_project_samples=[],
    )


def _metric_metadata(
    *,
    metric: HeatmapMetric,
    dataset: TransactionDataset,
    accessibility_run: HeatmapAccessibilityRun | None,
    resolved_weights: dict[str, float] | None = None,
    resolved_profile: str | None = None,
) -> TransactionHeatmapMetricMetadataResponse:
    if metric == "psf":
        return TransactionHeatmapMetricMetadataResponse(
            metric="psf",
            unit="psf",
            signal_key="psf_signal",
        )
    if metric == "price":
        price_dataset = (
            typing_cast(Literal["sale", "rental"], dataset)
            if dataset in {"sale", "rental"}
            else None
        )
        return TransactionHeatmapMetricMetadataResponse(
            metric="price",
            unit="sgd",
            signal_key="price_signal",
            price_dataset=price_dataset,
        )
    accessibility_meta = None
    if accessibility_run is not None:
        weights_for_meta = resolved_weights if resolved_weights is not None else {}
        accessibility_meta = TransactionHeatmapAccessibilityMetadataResponse(
            run_id=accessibility_run.id,
            as_of=accessibility_run.as_of,
            inputs_fingerprint=accessibility_run.inputs_fingerprint,
            weights=weights_for_meta,
            radius_m={
                "train_proximity": float(accessibility_run.train_radius_m),
                "bus_proximity": float(accessibility_run.bus_radius_m),
                "facilities_proximity": float(accessibility_run.facilities_radius_m),
            },
            profile=resolved_profile,
        )
    return TransactionHeatmapMetricMetadataResponse(
        metric="accessibility",
        unit="score",
        signal_key="accessibility_score",
        accessibility=accessibility_meta,
    )


def _resolve_transaction_sort_column(
    sort_by: str | None,
    dataset: TransactionDataset,
    *,
    project_display_column: ColumnElement[str] | None = None,
):
    """Resolve sort key, including dataset-aware monetary field behavior."""
    sort_key = sort_by or ""
    if sort_key == "project" and project_display_column is not None:
        return project_display_column

    sort_col = _TRANSACTION_SORT_COLUMNS.get(sort_key)
    if sort_col is None:
        return None

    if sort_key in {"price_sgd", "rent_sgd"}:
        if dataset == "sale":
            return Transaction.price_sgd
        if dataset == "rental":
            return Transaction.rent_sgd
        return func.coalesce(Transaction.price_sgd, Transaction.rent_sgd)

    return sort_col


def _apply_transaction_filters(
    stmt: Select,
    *,
    sqft_min: float | None,
    sqft_max: float | None,
    contract_date_from: date | None,
    contract_date_to: date | None,
    property_id: int | None,
) -> Select:
    """Apply optional sqft, date range, and property_id filters to a transaction query.

    When sqft_min or sqft_max is provided, rows with null size_sqft are excluded.

    Size values are stored as floats (sqm→sqft conversion produces fractional
    values like 699.65 for a 65 sqm unit).  Users enter whole-number filters,
    so we round the stored value before comparison to avoid excluding records
    that are nominally at the boundary (e.g. min=700 should match 699.65 sqft).
    """
    rounded_sqft = func.round(cast(Transaction.size_sqft, Numeric), 0)
    if sqft_min is not None:
        stmt = stmt.where(
            Transaction.size_sqft.is_not(None),
            rounded_sqft >= sqft_min,
        )
    if sqft_max is not None:
        stmt = stmt.where(
            Transaction.size_sqft.is_not(None),
            rounded_sqft <= sqft_max,
        )
    if contract_date_from is not None:
        stmt = stmt.where(
            Transaction.contract_date
            >= datetime.combine(contract_date_from, time.min).replace(tzinfo=None)
        )
    if contract_date_to is not None:
        stmt = stmt.where(
            Transaction.contract_date
            <= datetime.combine(contract_date_to, time.max).replace(tzinfo=None)
        )
    if property_id is not None:
        stmt = stmt.where(Transaction.property_id == property_id)
    return stmt


@dataclass(frozen=True, slots=True)
class TransactionsQuery:
    project: str | None = None
    district: str | None = None
    dataset: TransactionDataset = "sale"
    segment: TransactionSegment = "all"
    sqft_min: float | None = None
    sqft_max: float | None = None
    contract_date_from: date | None = None
    contract_date_to: date | None = None
    property_id: int | None = None
    page: int = 1
    per_page: int = 50
    sort_by: str | None = None
    sort_dir: Literal["asc", "desc"] = "desc"


@observed_application_query(
    "transactions",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: len(result.items),
)
async def query_transactions(
    session: AsyncSession,
    params: TransactionsQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> PaginatedTransactionsResponse:
    """Return recent transactions with optional filters and pagination."""
    # Build base query
    project_display_column = _canonical_display_project_expr(
        Transaction.project,
        Property.canonical_name,
    )
    stmt = (
        select(Transaction)
        .outerjoin(Property, Property.id == Transaction.property_id)
        .options(selectinload(Transaction.canonical_property))
    )

    if params.project is not None:
        stmt = stmt.where(project_display_column.ilike(f"%{params.project}%"))
    if params.district is not None:
        stmt = stmt.where(Transaction.district == params.district)
    stmt = stmt.where(_dataset_clause(params.dataset))
    stmt = stmt.where(_segment_clause(params.segment))

    stmt = _apply_transaction_filters(
        stmt,
        sqft_min=params.sqft_min,
        sqft_max=params.sqft_max,
        contract_date_from=params.contract_date_from,
        contract_date_to=params.contract_date_to,
        property_id=params.property_id,
    )

    # Count total matching rows
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await session.execute(count_stmt)
    total = total_result.scalar_one()

    # Sort
    order_fn = asc if params.sort_dir == "asc" else desc
    sort_col = _resolve_transaction_sort_column(
        params.sort_by,
        params.dataset,
        project_display_column=project_display_column,
    )
    if sort_col is not None:
        stmt = stmt.order_by(order_fn(sort_col))
    else:
        stmt = stmt.order_by(desc(Transaction.contract_date))

    # Paginate
    offset = (params.page - 1) * params.per_page
    stmt = stmt.offset(offset).limit(params.per_page)

    result = await session.execute(stmt)
    transactions = result.scalars().all()

    return PaginatedTransactionsResponse(
        items=[_build_transaction_response(row) for row in transactions],
        page=params.page,
        per_page=params.per_page,
        total=total,
    )


_MAX_NEARBY_RADIUS_KM = 5.0
_DEFAULT_NEARBY_RADIUS_KM = 0.5


@dataclass(frozen=True, slots=True)
class NearbyTransactionsQuery:
    lat: float | None = None
    lon: float | None = None
    radius_km: float = _DEFAULT_NEARBY_RADIUS_KM
    dataset: TransactionDataset = "sale"
    segment: TransactionSegment = "all"
    sqft_min: float | None = None
    sqft_max: float | None = None
    contract_date_from: date | None = None
    contract_date_to: date | None = None
    page: int = 1
    per_page: int = 50
    sort_by: str | None = None
    sort_dir: Literal["asc", "desc"] = "desc"


@observed_application_query(
    "transactions_nearby",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: len(result.items),
)
async def query_transactions_nearby(
    session: AsyncSession,
    params: NearbyTransactionsQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> PaginatedTransactionsResponse:
    """Return transactions from properties within given radius using PostGIS ST_DWithin."""
    if params.lat is None or params.lon is None:
        raise ApplicationQueryValidationError("lat and lon are required parameters")

    # Clamp radius to the maximum allowed value
    effective_radius_km = min(params.radius_km, _MAX_NEARBY_RADIUS_KM)
    radius_m = effective_radius_km * 1000.0

    # Use ST_DWithin on geography cast for meter-accurate distance calculation.
    # Properties with null lat or lon are excluded by the INNER JOIN on Property
    # combined with the spatial predicate (nulls can never satisfy ST_DWithin).
    spatial_clause = text(
        "ST_DWithin("
        "ST_SetSRID(ST_MakePoint(properties.lon, properties.lat), 4326)::geography,"
        "ST_SetSRID(ST_MakePoint(:origin_lon, :origin_lat), 4326)::geography,"
        ":radius_m"
        ")"
    ).bindparams(origin_lat=params.lat, origin_lon=params.lon, radius_m=radius_m)

    project_display_column = _canonical_display_project_expr(
        Transaction.project,
        Property.canonical_name,
    )

    stmt = (
        select(Transaction)
        .join(Property, Property.id == Transaction.property_id)
        .options(selectinload(Transaction.canonical_property))
        .where(
            Property.lat.is_not(None),
            Property.lon.is_not(None),
        )
        .where(spatial_clause)
    )

    stmt = stmt.where(_dataset_clause(params.dataset))
    stmt = stmt.where(_segment_clause(params.segment))

    stmt = _apply_transaction_filters(
        stmt,
        sqft_min=params.sqft_min,
        sqft_max=params.sqft_max,
        contract_date_from=params.contract_date_from,
        contract_date_to=params.contract_date_to,
        property_id=None,
    )

    # Count total matching rows
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total_result = await session.execute(count_stmt)
    total = total_result.scalar_one()

    # Sort
    order_fn = asc if params.sort_dir == "asc" else desc
    sort_col = _resolve_transaction_sort_column(
        params.sort_by,
        params.dataset,
        project_display_column=project_display_column,
    )
    if sort_col is not None:
        stmt = stmt.order_by(order_fn(sort_col))
    else:
        stmt = stmt.order_by(desc(Transaction.contract_date))

    # Paginate
    offset = (params.page - 1) * params.per_page
    stmt = stmt.offset(offset).limit(params.per_page)

    result = await session.execute(stmt)
    transactions = result.scalars().all()

    return PaginatedTransactionsResponse(
        items=[_build_transaction_response(row) for row in transactions],
        page=params.page,
        per_page=params.per_page,
        total=total,
    )


def _parse_weights_param(weights_raw: str | None) -> dict[str, int] | None:
    """Parse the weights query parameter (JSON string) to a dict or None."""
    if weights_raw is None:
        return None
    try:
        parsed = json.loads(weights_raw)
    except (json.JSONDecodeError, ValueError):
        raise ApplicationQueryValidationError(
            'weights must be a valid JSON object, e.g. {"train_station":80,"bus_stop":40}'
        ) from None
    if not isinstance(parsed, dict):
        raise ApplicationQueryValidationError(
            "weights must be a JSON object mapping family codes to integers (0-100)."
        )
    # Validate that all values are integers in 0-100
    coerced: dict[str, int] = {}
    for k, v in parsed.items():
        if not isinstance(k, str):
            raise ApplicationQueryValidationError("weights keys must be strings.")
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ApplicationQueryValidationError(f"Weight for '{k}' must be a number.")
        int_v = int(v)
        if int_v < 0 or int_v > 100:
            raise ApplicationQueryValidationError(f"Weight for '{k}' must be in the range 0-100.")
        coerced[k] = int_v
    return coerced


@dataclass(frozen=True, slots=True)
class TransactionHeatmapQuery:
    contract_date_from: date | None = None
    contract_date_to: date | None = None
    room_count: int | None = None
    room_count_min: int | None = None
    sqft_min: float | None = None
    sqft_max: float | None = None
    tenure_min: int | None = None
    tenure_max: int | None = None
    price_min: float | None = None
    price_max: float | None = None
    property_class: PropertyClass | None = None
    dataset: TransactionDataset = "all"
    metric: HeatmapMetric = "psf"
    segment: TransactionSegment = "all"
    zoom: int = 15
    max_points: int = 2000
    min_lat: float | None = None
    max_lat: float | None = None
    min_lon: float | None = None
    max_lon: float | None = None
    weights: str | None = None
    weight_profile: str | None = None


@observed_application_query(
    "transaction_heatmap",
    transaction_owner="caller",
    parameter_name="params",
    row_count=lambda result: len(result.items),
)
async def query_transaction_heatmap(
    session: AsyncSession,
    settings: Settings,
    params: TransactionHeatmapQuery,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> TransactionHeatmapResponse:
    """Return backend-aggregated heatmap cells resolved to canonical properties."""
    contract_date_from = params.contract_date_from
    contract_date_to = params.contract_date_to
    room_count = params.room_count
    room_count_min = params.room_count_min
    sqft_min = params.sqft_min
    sqft_max = params.sqft_max
    tenure_min = params.tenure_min
    tenure_max = params.tenure_max
    price_min = params.price_min
    price_max = params.price_max
    property_class = params.property_class
    dataset = params.dataset
    metric = params.metric
    segment = params.segment
    zoom = params.zoom
    max_points = params.max_points
    min_lat = params.min_lat
    max_lat = params.max_lat
    min_lon = params.min_lon
    max_lon = params.max_lon
    weights = params.weights
    weight_profile = params.weight_profile

    _validate_heatmap_filters(contract_date_from, contract_date_to, sqft_min, sqft_max)

    grid_size_deg = _heatmap_grid_size_deg(zoom)
    viewport_bounds = _resolve_heatmap_viewport(
        min_lat=min_lat,
        max_lat=max_lat,
        min_lon=min_lon,
        max_lon=max_lon,
        grid_size_deg=grid_size_deg,
    )

    # Parse weight param if provided
    weights_dict = _parse_weights_param(weights)

    accessibility_run: HeatmapAccessibilityRun | None = None
    resolved_weights: dict[str, float] = {}
    resolved_profile: str | None = None

    filtered_transactions_stmt = select(
        Transaction.id.label("transaction_id"),
        Transaction.project.label("project"),
        Transaction.property_id.label("property_id"),
    ).where(
        Transaction.project.is_not(None),
        Transaction.project != "",
    )

    if contract_date_from is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            Transaction.contract_date
            >= datetime.combine(contract_date_from, time.min).replace(tzinfo=None)
        )
    if contract_date_to is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            Transaction.contract_date
            <= datetime.combine(contract_date_to, time.max).replace(tzinfo=None)
        )
    if room_count is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            room_count_sql_clause(
                typing_cast(ColumnElement[str | None], Transaction.property_type),
                room_count,
            )
        )
    elif room_count_min is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            or_(
                *[
                    room_count_sql_clause(
                        typing_cast(ColumnElement[str | None], Transaction.property_type),
                        rc,
                    )
                    for rc in range(room_count_min, 13)
                ]
            )
        )
    heatmap_rounded_sqft = func.round(cast(Transaction.size_sqft, Numeric), 0)
    if sqft_min is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            heatmap_rounded_sqft >= sqft_min
        )
    if sqft_max is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            heatmap_rounded_sqft <= sqft_max
        )
    if tenure_min is not None:
        # Freehold (NULL lease_total_years) passes min-tenure — treat as infinite.
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            or_(
                Transaction.lease_total_years.is_(None),
                Transaction.lease_total_years >= tenure_min,
            )
        )
    if tenure_max is not None:
        # Freehold excluded by max-tenure — infinite tenure exceeds any cap.
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            Transaction.lease_total_years <= tenure_max
        )
    if price_min is not None or price_max is not None:
        # Apply price filter to the appropriate column based on dataset.
        # For dataset=all, filter on whichever price column is non-null.
        if dataset == "sale":
            price_col = Transaction.price_sgd
        elif dataset == "rental":
            price_col = Transaction.rent_sgd
        else:
            price_col = func.coalesce(Transaction.price_sgd, Transaction.rent_sgd)
        if price_min is not None:
            filtered_transactions_stmt = filtered_transactions_stmt.where(price_col >= price_min)
        if price_max is not None:
            filtered_transactions_stmt = filtered_transactions_stmt.where(price_col <= price_max)
    if property_class is not None:
        filtered_transactions_stmt = filtered_transactions_stmt.where(
            property_class_sql_clause(
                typing_cast(ColumnElement[str | None], Transaction.property_type),
                property_class,
                housing_segment_column=typing_cast(
                    ColumnElement[str | None], Transaction.housing_segment
                ),
            )
        )

    if metric == "price" and dataset == "all":
        raise ApplicationQueryValidationError(
            "metric=price requires dataset=sale or dataset=rental"
        )

    filtered_transactions_stmt = filtered_transactions_stmt.where(_dataset_clause(dataset))
    filtered_transactions_stmt = filtered_transactions_stmt.where(_segment_clause(segment))

    if metric == "accessibility":
        accessibility_run, _ = await load_latest_accessibility_scores(session)
        if accessibility_run is None:
            return TransactionHeatmapResponse(
                items=[],
                total=0,
                zoom=zoom,
                grid_size_deg=grid_size_deg,
                max_points=max_points,
                metric_metadata=_metric_metadata(
                    metric=metric,
                    dataset=dataset,
                    accessibility_run=None,
                ),
                scale=None,
                diagnostics=_empty_heatmap_diagnostics(),
            )

        # Load the current set of FacilityFamily codes dynamically so that new
        # families added to the DB are automatically recognised as valid weight keys.
        known_family_codes = await _load_known_family_codes(session)

        resolved_weights, resolved_profile, weight_error = resolve_weights(
            weights_param=weights_dict,
            weight_profile_param=weight_profile,
            scoring_config=settings.scoring_config,
            known_family_codes=known_family_codes,
        )
        if weight_error is not None:
            raise ApplicationQueryValidationError(weight_error, category="bad_request")
        if not resolved_weights:
            raise ApplicationQueryUnavailableError(
                "No active accessibility weight dimensions are available."
            )

        metric_signal_expr = _build_weighted_accessibility_signal_expr(resolved_weights)

        accessibility_scores = (
            select(
                HeatmapAccessibilityScore.property_id.label("property_id"),
                metric_signal_expr.label("metric_signal"),
            )
            .where(HeatmapAccessibilityScore.run_id == accessibility_run.id)
            .subquery()
        )
        filtered_transactions_stmt = filtered_transactions_stmt.join(
            accessibility_scores,
            accessibility_scores.c.property_id == Transaction.property_id,
        ).add_columns(accessibility_scores.c.metric_signal.label("metric_signal"))
    else:
        filtered_transactions_stmt = filtered_transactions_stmt.add_columns(
            transaction_metric_signal_expr(metric=metric, dataset=dataset).label("metric_signal")
        )

    filtered_transactions = filtered_transactions_stmt.subquery()
    metric_transactions_stmt = select(
        filtered_transactions.c.transaction_id,
        filtered_transactions.c.project,
        filtered_transactions.c.metric_signal,
        filtered_transactions.c.property_id,
    ).where(filtered_transactions.c.metric_signal.is_not(None))
    metric_transactions = metric_transactions_stmt.subquery()

    display_project_expr = _canonical_display_project_expr(
        metric_transactions.c.project,
        Property.canonical_name,
    )
    diagnostic_rows = (
        select(
            metric_transactions.c.transaction_id,
            metric_transactions.c.project.label("source_project"),
            metric_transactions.c.metric_signal,
            metric_transactions.c.property_id,
            Property.resolution_status.label("resolution_status"),
            Property.lat.label("lat"),
            Property.lon.label("lon"),
            display_project_expr.label("display_project"),
            and_(
                metric_transactions.c.property_id.is_not(None),
                Property.lat.is_not(None),
                Property.lon.is_not(None),
            ).label("map_resolved"),
        )
        .select_from(
            metric_transactions.outerjoin(
                Property,
                Property.id == metric_transactions.c.property_id,
            )
        )
        .cte("diagnostic_rows")
    )

    resolved_points = (
        select(
            diagnostic_rows.c.display_project.label("project"),
            diagnostic_rows.c.lat,
            diagnostic_rows.c.lon,
            diagnostic_rows.c.metric_signal,
            cast(func.floor(diagnostic_rows.c.lat / grid_size_deg), Integer).label("lat_bucket"),
            cast(func.floor(diagnostic_rows.c.lon / grid_size_deg), Integer).label("lon_bucket"),
        )
        .where(diagnostic_rows.c.map_resolved.is_(True))
        .cte("resolved_points")
    )

    project_counts = (
        select(
            resolved_points.c.lat_bucket,
            resolved_points.c.lon_bucket,
            resolved_points.c.project,
            func.count().label("project_transaction_count"),
        )
        .group_by(
            resolved_points.c.lat_bucket,
            resolved_points.c.lon_bucket,
            resolved_points.c.project,
        )
        .cte("project_counts")
    )

    ranked_projects = select(
        project_counts.c.lat_bucket,
        project_counts.c.lon_bucket,
        project_counts.c.project,
        func.row_number()
        .over(
            partition_by=(
                project_counts.c.lat_bucket,
                project_counts.c.lon_bucket,
            ),
            order_by=(
                desc(project_counts.c.project_transaction_count),
                asc(project_counts.c.project),
            ),
        )
        .label("project_rank"),
    ).cte("ranked_projects")

    aggregated_bins = (
        select(
            ranked_projects.c.project.label("project"),
            func.avg(resolved_points.c.lat).label("lat"),
            func.avg(resolved_points.c.lon).label("lon"),
            func.avg(resolved_points.c.metric_signal).label("psf_signal"),
            func.count().label("transaction_count"),
            resolved_points.c.lat_bucket,
            resolved_points.c.lon_bucket,
        )
        .join(
            ranked_projects,
            (ranked_projects.c.lat_bucket == resolved_points.c.lat_bucket)
            & (ranked_projects.c.lon_bucket == resolved_points.c.lon_bucket)
            & (ranked_projects.c.project_rank == 1),
        )
        .group_by(
            ranked_projects.c.project,
            resolved_points.c.lat_bucket,
            resolved_points.c.lon_bucket,
        )
        .cte("aggregated_bins")
    )

    heatmap_stmt = select(
        aggregated_bins.c.project,
        aggregated_bins.c.lat,
        aggregated_bins.c.lon,
        aggregated_bins.c.psf_signal,
        aggregated_bins.c.transaction_count,
    )
    if viewport_bounds is not None:
        heatmap_stmt = heatmap_stmt.where(
            aggregated_bins.c.lat >= viewport_bounds.min_lat,
            aggregated_bins.c.lat <= viewport_bounds.max_lat,
            aggregated_bins.c.lon >= viewport_bounds.min_lon,
            aggregated_bins.c.lon <= viewport_bounds.max_lon,
        )
    heatmap_stmt = heatmap_stmt.order_by(
        desc(aggregated_bins.c.transaction_count),
        desc(aggregated_bins.c.psf_signal),
        asc(aggregated_bins.c.project),
    ).limit(max_points)

    rows = (await session.execute(heatmap_stmt)).all()

    filtered_transactions_total = (
        await session.execute(select(func.count(filtered_transactions.c.transaction_id)))
    ).scalar_one()
    filtered_transactions_with_psf = (
        await session.execute(select(func.count(metric_transactions.c.transaction_id)))
    ).scalar_one()
    resolved_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.map_resolved.is_(True)
            )
        )
    ).scalar_one()
    scale_row = (
        await session.execute(
            select(
                func.min(aggregated_bins.c.psf_signal).label("min_psf"),
                func.percentile_cont(0.1)
                .within_group(aggregated_bins.c.psf_signal)
                .label("lower_psf"),
                func.percentile_cont(0.5)
                .within_group(aggregated_bins.c.psf_signal)
                .label("mid_psf"),
                func.percentile_cont(0.9)
                .within_group(aggregated_bins.c.psf_signal)
                .label("upper_psf"),
                func.max(aggregated_bins.c.psf_signal).label("max_psf"),
                func.min(aggregated_bins.c.transaction_count).label("min_count"),
                func.percentile_cont(0.5)
                .within_group(aggregated_bins.c.transaction_count)
                .label("median_count"),
                func.max(aggregated_bins.c.transaction_count).label("max_count"),
            )
        )
    ).one()

    resolved_project_keys = (
        await session.execute(
            select(
                func.count(
                    func.distinct(_canonical_project_key_expr(diagnostic_rows.c.display_project))
                )
            ).where(diagnostic_rows.c.map_resolved.is_(True))
        )
    ).scalar_one()
    unresolved_project_keys = (
        await session.execute(
            select(
                func.count(
                    func.distinct(_canonical_project_key_expr(diagnostic_rows.c.display_project))
                )
            ).where(diagnostic_rows.c.map_resolved.is_(False))
        )
    ).scalar_one()

    unresolved_projects_rows = (
        await session.execute(
            select(
                diagnostic_rows.c.display_project.label("project"),
                func.count(diagnostic_rows.c.transaction_id).label("transaction_count"),
            )
            .where(diagnostic_rows.c.map_resolved.is_(False))
            .group_by(diagnostic_rows.c.display_project)
            .order_by(
                desc(func.count(diagnostic_rows.c.transaction_id)),
                asc(diagnostic_rows.c.display_project),
            )
            .limit(10)
        )
    ).all()
    resolved_verified_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.map_resolved.is_(True),
                diagnostic_rows.c.resolution_status == "verified",
            )
        )
    ).scalar_one()
    resolved_inferred_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.map_resolved.is_(True),
                diagnostic_rows.c.resolution_status == "inferred",
            )
        )
    ).scalar_one()
    resolved_unresolved_status_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.map_resolved.is_(True),
                diagnostic_rows.c.resolution_status == "unresolved",
            )
        )
    ).scalar_one()
    unresolved_missing_property_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.property_id.is_(None)
            )
        )
    ).scalar_one()
    unresolved_missing_coordinates_transactions = (
        await session.execute(
            select(func.count(diagnostic_rows.c.transaction_id)).where(
                diagnostic_rows.c.property_id.is_not(None),
                diagnostic_rows.c.map_resolved.is_(False),
            )
        )
    ).scalar_one()

    items = [
        TransactionHeatmapPointResponse(
            project=str(row.project),
            lat=float(row.lat),
            lon=float(row.lon),
            psf_signal=round(float(row.psf_signal), 2),
            transaction_count=int(row.transaction_count),
        )
        for row in rows
    ]

    unresolved_transactions = max(
        0,
        int(filtered_transactions_with_psf) - int(resolved_transactions),
    )
    diagnostics = TransactionHeatmapDiagnosticsResponse(
        filtered_transactions=int(filtered_transactions_total),
        filtered_transactions_with_psf=int(filtered_transactions_with_psf),
        resolved_transactions=int(resolved_transactions),
        unresolved_transactions=unresolved_transactions,
        resolved_verified_transactions=int(resolved_verified_transactions),
        resolved_inferred_transactions=int(resolved_inferred_transactions),
        resolved_unresolved_status_transactions=int(resolved_unresolved_status_transactions),
        unresolved_missing_property_transactions=int(unresolved_missing_property_transactions),
        unresolved_missing_coordinates_transactions=int(
            unresolved_missing_coordinates_transactions
        ),
        resolved_project_keys=int(resolved_project_keys),
        unresolved_project_keys=int(unresolved_project_keys),
        unresolved_project_samples=[
            TransactionHeatmapUnresolvedProjectResponse(
                project=str(row.project),
                transaction_count=int(row.transaction_count),
            )
            for row in unresolved_projects_rows
        ],
    )
    metric_metadata = _metric_metadata(
        metric=metric,
        dataset=dataset,
        accessibility_run=accessibility_run,
        resolved_weights=(resolved_weights if metric == "accessibility" else None),
        resolved_profile=resolved_profile if metric == "accessibility" else None,
    )

    scale = (
        TransactionHeatmapScaleResponse(
            min_psf=float(scale_row.min_psf),
            lower_psf=float(scale_row.lower_psf),
            mid_psf=float(scale_row.mid_psf),
            upper_psf=float(scale_row.upper_psf),
            max_psf=float(scale_row.max_psf),
            min_count=int(scale_row.min_count),
            median_count=float(scale_row.median_count),
            max_count=int(scale_row.max_count),
        )
        if scale_row.min_psf is not None
        else None
    )

    return TransactionHeatmapResponse(
        items=items,
        total=len(items),
        zoom=zoom,
        grid_size_deg=grid_size_deg,
        max_points=max_points,
        metric_metadata=metric_metadata,
        scale=scale,
        diagnostics=diagnostics,
    )
