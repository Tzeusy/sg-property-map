"""Utilities for resolving accessibility heatmap weights."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AccessibilityDimensionSchema(BaseModel):
    """A single accessibility weight dimension (one per facility family)."""

    code: str
    display_name: str
    hidden_by_default: bool = False
    tooltip: str | None = None


class _BuiltinWeightProfile(BaseModel):
    """Built-in accessibility weighting preset from scoring config."""

    name: str
    weights: dict[str, int] = Field(default_factory=dict)


def load_builtin_presets(scoring_config: dict[str, Any]) -> list[_BuiltinWeightProfile]:
    """Load built-in weight presets from scoring config."""
    raw_presets = scoring_config.get("accessibility_weight_presets", [])
    if not isinstance(raw_presets, list):
        return []

    presets: list[_BuiltinWeightProfile] = []
    for item in raw_presets:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        weights_raw = item.get("weights", {})
        weights = (
            {k: int(v) for k, v in weights_raw.items() if isinstance(v, (int, float))}
            if isinstance(weights_raw, dict)
            else {}
        )
        presets.append(_BuiltinWeightProfile(name=name.strip(), weights=weights))
    return presets


def resolve_weights(
    *,
    weights_param: dict[str, int] | None,
    weight_profile_param: str | None,
    scoring_config: dict[str, Any],
    known_family_codes: set[str],
) -> tuple[dict[str, float], str | None, str | None]:
    """Resolve and normalize weights for accessibility heatmap scoring.

    Priority: explicit weights > named built-in profile > default built-in profile.

    Returns ``(normalized_weights, resolved_profile_name, error_message)`` where
    ``normalized_weights`` sums to 1.0 over active dimensions.
    """
    builtins = load_builtin_presets(scoring_config)

    raw_weights: dict[str, int] | None = None
    resolved_profile_name: str | None = None

    if weights_param is not None:
        raw_weights = weights_param
    elif weight_profile_param is not None:
        matched = next(
            (
                preset
                for preset in builtins
                if preset.name.lower() == weight_profile_param.strip().lower()
            ),
            None,
        )
        if matched is None:
            return {}, None, f"Weight profile '{weight_profile_param}' is not recognized."
        raw_weights = matched.weights
        resolved_profile_name = matched.name
    else:
        default = next(
            (preset for preset in builtins if preset.name.lower() == "default"),
            builtins[0] if builtins else None,
        )
        if default is not None:
            raw_weights = default.weights
            resolved_profile_name = default.name

    if raw_weights is None:
        raw_weights = {}

    filtered = {code: value for code, value in raw_weights.items() if code in known_family_codes}
    normalized = _normalize_weights(filtered)

    # Fall back to default built-in profile when selected weights collapse to zero.
    if not normalized:
        default = next(
            (preset for preset in builtins if preset.name.lower() == "default"),
            builtins[0] if builtins else None,
        )
        if default is not None:
            fallback_filtered = {
                code: value
                for code, value in default.weights.items()
                if code in known_family_codes
            }
            normalized = _normalize_weights(fallback_filtered)
            resolved_profile_name = default.name

    return normalized, resolved_profile_name, None


def _normalize_weights(raw: dict[str, int]) -> dict[str, float]:
    """Normalize integer weights to sum-to-1 over active dimensions."""
    active = {code: value for code, value in raw.items() if value > 0}
    total = sum(active.values())
    if total <= 0:
        return {}
    return {code: round(value / total, 6) for code, value in active.items()}
