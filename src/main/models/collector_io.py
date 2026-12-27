from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class CollectorInput(BaseModel):
    """Input to any collector. Defines what to collect."""

    source_name: str
    source_base_url: str
    collection_strategy: str
    rate_limit_rpm: int | None = None
    listing_type: str | None = None
    property_type: str | None = None
    developments: list[str] = []

    @property
    def search_terms(self) -> list[str]:
        """Return the list of terms to search portals for.

        Uses explicit requirement target areas only.
        """
        return self.developments


class RawListing(BaseModel):
    """Raw listing as extracted from a portal. Portal-specific fields allowed."""

    source_name: str
    source_url: str
    raw_data: dict
    fetched_at: datetime


class NormalizedListing(BaseModel):
    """Normalized listing conforming to the unified schema."""

    fingerprint: str
    source_name: str
    url: str
    project: str
    address: str
    size_sqft: float | None = None
    property_type: str
    rent_sgd: float | None = None
    price_sgd: float | None = None
    bedrooms: int | None = None
    study: bool | None = None
    lat: float | None = None
    lon: float | None = None
    fetched_at: datetime


class RunCostTelemetry(BaseModel):
    """Per-run cost telemetry for a single collector execution.

    Tracks the number of page fetches, client sessions initiated, and an
    estimated cost in SGD cents so operators can audit and cap upstream
    collection usage.

    Attributes:
        page_fetches: Total number of page or batch fetch calls issued to the
            collection strategy.
        proxy_sessions: Number of new transport or browser sessions started
            during the run.
        estimated_cost_sgd_cents: Estimated monetary cost of this run in SGD
            cents, calculated from per-request cost rates configured in
            ``sources.yaml``.  ``None`` when no cost model is configured.
        developments_collected: Number of target-area development terms actually
            fetched (may be less than the input list when capped by cost guards).
        slices_per_development: Mapping of development name to the number of
            slice fetches issued for that development.
    """

    page_fetches: int = 0
    proxy_sessions: int = 0
    estimated_cost_sgd_cents: float | None = None
    developments_collected: int = 0
    slices_per_development: dict[str, int] = {}


class CoverageTelemetry(BaseModel):
    """Coverage telemetry for a single collector run.

    Tracks collection completeness metrics so gaps can be quantified and
    compared against manual spot-checks or previous runs.

    Attributes:
        query_variants_attempted: Number of distinct search terms (developments)
            used in this run.
        pages_fetched: Total number of page/slice fetches issued (across all
            developments and price-slice iterations).
        pages_with_listings: Fetches that returned at least one listing card.
        pages_empty_or_blocked: Fetches that returned zero listing cards.
            A high ratio vs ``pages_fetched`` may indicate anti-bot blocking.
        unique_listings_captured: Total deduplicated listing IDs seen across
            all developments and slices.
        price_plateau_stops: Number of times the price-slice window stopped
            because the price did not advance (duplicate-price guard).
        max_price_seen: Highest price (rent or sale) observed across all
            listings in this run.  None if no listings were found.
    """

    query_variants_attempted: int = 0
    pages_fetched: int = 0
    pages_with_listings: int = 0
    pages_empty_or_blocked: int = 0
    unique_listings_captured: int = 0
    price_plateau_stops: int = 0
    max_price_seen: float | None = None


class CollectorOutput(BaseModel):
    """Output from a collector run."""

    source_name: str
    listings: list[NormalizedListing]
    raw_count: int
    normalized_count: int
    errors: list[str] = []
    duration_seconds: float
    cost_telemetry: RunCostTelemetry | None = None
    coverage: CoverageTelemetry | None = None
    challenge_count: int = 0
    """Number of anti-bot challenge events encountered during this run.

    Incremented each time the strategy detects a challenge page (e.g. a
    Cloudflare "Just a moment" page).  A non-zero value indicates that
    the portal is actively attempting to block automated collection.
    This metric is surfaced in run reporting and pipeline results to make
    challenge-rate trends observable over time.
    """
