"""Pydantic schemas for accessibility weight profiles and dimensions."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field


class AccessibilityWeightDimension(BaseModel):
    """A single accessibility radar dimension (one per FacilityFamily)."""

    code: str
    """FacilityFamily.code — stable machine identifier."""

    display_name: str
    """Human-readable label for the radar axis."""


class AccessibilityWeightProfile(BaseModel):
    """A named set of per-family accessibility weights."""

    name: str
    """Profile name (unique per user, case-insensitive; must not match built-in names)."""

    description: str = ""
    """Optional human-readable description of the profile's intended use."""

    weights: dict[str, Annotated[int, Field(ge=0, le=100)]]
    """Per-family integer weights in range [0, 100].

    Keys are FacilityFamily.code values. Keys not present in the current
    dimension set are silently ignored at scoring time.  Zero-weight keys are
    excluded from the normalized sum-to-1 vector.
    """

    builtin: bool = False
    """True for config-driven presets; False for user-created custom profiles."""
