"""Framework-neutral configuration application queries."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from main.application.queries.observability import (
    INTERNAL_QUERY_CONTEXT,
    ApplicationQueryContext,
    observed_application_query,
)
from main.config.shortlist import load_registry
from main.models.geodata import FacilityFamily
from main.services.accessibility_weight_profiles import AccessibilityDimensionSchema


@observed_application_query(
    "developments",
    transaction_owner="none",
    parameter_name=None,
    row_count=len,
)
async def query_developments(
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> list[str]:
    """Return canonical development names from the shortlist registry."""
    return load_registry().canonical_names


@observed_application_query(
    "accessibility_dimensions",
    transaction_owner="caller",
    parameter_name=None,
    row_count=len,
)
async def query_accessibility_dimensions(
    session: AsyncSession,
    *,
    context: ApplicationQueryContext = INTERNAL_QUERY_CONTEXT,
) -> list[AccessibilityDimensionSchema]:
    """Return the heatmap accessibility weight dimensions available for custom weighting.

    Queries FacilityFamily records at runtime so that new families ingested after
    deployment automatically appear as radar axes. Results are ordered alphabetically
    by code.
    """
    # Codes that overlap with other dimensions and should not appear as
    # separate radar axes (e.g. train_station_exit overlaps train_station).
    excluded_dimension_codes = {"train_station_exit"}

    tooltip_overrides_by_code = {
        "centrality": (
            "Proximity to Singapore's city core and major central business areas."
            " Higher score means easier access to the central region."
        ),
        "eastie": (
            "Preference signal for east-side neighborhoods"
            " (for example Tampines, Bedok, and Pasir Ris)."
        ),
        "expressway": (
            "Proximity to the nearest expressway segment."
            " A heuristic for expressway access - uses"
            " perpendicular distance to road geometry,"
            " not actual exit/on-ramp locations."
        ),
        "malaysian": (
            "Proximity to Woodlands and Tuas checkpoints - for frequent cross-border commuters."
        ),
        "northeaster": (
            "Preference signal for northeast neighborhoods"
            " (for example Hougang, Sengkang, and Punggol)."
        ),
        "northerner": (
            "Preference signal for north-side neighborhoods"
            " (for example Yishun, Woodlands, and Sembawang)."
        ),
        "value_for_money": (
            "Lease-normalized sale PSF ranked within"
            " similar-sized units. Lower $/sqft per"
            " remaining lease year = higher score."
            " Freehold treated as 120 years."
        ),
        "westerner": (
            "Preference signal for west-side neighborhoods"
            " (for example Jurong, Clementi, and Bukit Batok)."
        ),
    }

    def _resolve_dimension_tooltip(code: str, display_name: str) -> str:
        override = tooltip_overrides_by_code.get(code)
        if override is not None:
            return override
        normalized_name = display_name.replace("📍", "").strip() or code.replace("_", " ")
        return (
            f"How easy it is to reach {normalized_name} from nearby homes. "
            "Higher score means places are closer and usually quicker to get to."
        )

    # Virtual dimensions not backed by FacilityFamily records.
    virtual_dimensions = [
        AccessibilityDimensionSchema(
            code="centrality",
            display_name="📍 Raffles Renegades",
            hidden_by_default=True,
        ),
        AccessibilityDimensionSchema(
            code="expressway",
            display_name="Expressways",
        ),
        AccessibilityDimensionSchema(
            code="eastie",
            display_name="📍 Tampines Tempests",
            hidden_by_default=True,
        ),
        AccessibilityDimensionSchema(
            code="malaysian",
            display_name="📍 Causeway Crew",
            hidden_by_default=True,
        ),
        AccessibilityDimensionSchema(
            code="northeaster",
            display_name="📍 Hougang Hooligans",
            hidden_by_default=True,
        ),
        AccessibilityDimensionSchema(
            code="northerner",
            display_name="📍 Yishun Yetis",
            hidden_by_default=True,
        ),
        AccessibilityDimensionSchema(
            code="value_for_money",
            display_name="Value",
        ),
        AccessibilityDimensionSchema(
            code="westerner",
            display_name="📍 Jurong Junglers",
            hidden_by_default=True,
        ),
    ]

    rows = (
        await session.execute(
            select(FacilityFamily.code, FacilityFamily.display_name)
            .where(FacilityFamily.code.notin_(excluded_dimension_codes))
            .order_by(FacilityFamily.code.asc())
        )
    ).all()
    dimensions = [
        AccessibilityDimensionSchema(
            code=row.code,
            display_name=row.display_name,
            tooltip=_resolve_dimension_tooltip(row.code, row.display_name),
        )
        for row in rows
    ]
    dimensions.extend(
        [
            AccessibilityDimensionSchema(
                code=dimension.code,
                display_name=dimension.display_name,
                hidden_by_default=dimension.hidden_by_default,
                tooltip=_resolve_dimension_tooltip(
                    dimension.code,
                    dimension.display_name,
                ),
            )
            for dimension in virtual_dimensions
        ]
    )
    dimensions.sort(key=lambda d: d.code)
    return dimensions
