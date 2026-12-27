"""Canonical property coordinate override loader.

Provides deterministic name -> lat/lon overrides for known properties whose
coordinates should not rely on inferred listing/geocoder values.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_PROPERTY_COORDINATE_OVERRIDES_PATH = (
    _PROJECT_ROOT / "config" / "property_coordinate_overrides.yaml"
)
_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")


def normalize_property_override_key(name: str) -> str:
    """Normalize property names into a deterministic override lookup key."""
    normalized = _NORMALIZE_RE.sub(" ", name.strip().lower())
    return " ".join(normalized.split())


def load_property_coordinate_overrides(
    *,
    path: Path | None = None,
) -> dict[str, tuple[float, float]]:
    """Load canonical property coordinate overrides from YAML.

    Returns a mapping keyed by normalized property names.
    """
    if path is None:
        return dict(_load_default_property_coordinate_overrides())
    return _load_property_coordinate_overrides_from_path(path)


@lru_cache(maxsize=1)
def _load_default_property_coordinate_overrides() -> dict[str, tuple[float, float]]:
    return _load_property_coordinate_overrides_from_path(_PROPERTY_COORDINATE_OVERRIDES_PATH)


def _load_property_coordinate_overrides_from_path(
    path: Path,
) -> dict[str, tuple[float, float]]:
    if not path.exists():
        return {}

    raw = yaml.safe_load(path.read_text()) or {}
    if not isinstance(raw, dict):
        raise ValueError(
            "property coordinate overrides file must be a mapping at top level "
            f"(got {type(raw).__name__})"
        )

    raw_overrides = raw.get("overrides")
    if not isinstance(raw_overrides, dict):
        raise ValueError(
            "property coordinate overrides file must define an 'overrides' mapping"
        )

    overrides: dict[str, tuple[float, float]] = {}
    for raw_name, raw_coords in raw_overrides.items():
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValueError("property coordinate override keys must be non-empty strings")
        if not isinstance(raw_coords, dict):
            raise ValueError(
                f"property coordinate override '{raw_name}' must be a mapping with lat/lon"
            )

        lat = raw_coords.get("lat")
        lon = raw_coords.get("lon")
        try:
            parsed_lat = float(lat)
            parsed_lon = float(lon)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"property coordinate override '{raw_name}' must define numeric lat/lon "
                f"(got lat={lat!r}, lon={lon!r})"
            ) from exc

        overrides[normalize_property_override_key(raw_name)] = (
            parsed_lat,
            parsed_lon,
        )

    return overrides


def resolve_property_coordinate_override(
    property_name: str,
    *,
    normalized_name_key: str | None = None,
    path: Path | None = None,
) -> tuple[float, float] | None:
    """Resolve an override coordinate for the provided property name."""
    lookup_key = (
        normalized_name_key
        if normalized_name_key is not None and normalized_name_key.strip()
        else normalize_property_override_key(property_name)
    )
    return load_property_coordinate_overrides(path=path).get(lookup_key)
