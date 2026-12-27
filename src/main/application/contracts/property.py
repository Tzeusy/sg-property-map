"""Framework-neutral canonical-property response contract."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class CanonicalPropertyResponse(BaseModel):
    """Canonical property identity + resolution metadata surfaced by APIs."""

    id: int
    canonical_name: str
    lat: float | None = None
    lon: float | None = None
    resolution_status: str
    coordinate_source: str | None = None
    primary_source: str
    tenure: str | None = None
    lease_commence_year: int | None = None
    lease_total_years: int | None = None

    model_config = ConfigDict(from_attributes=True)
