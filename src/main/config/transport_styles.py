"""Canonical transport style metadata for backend map payload contracts."""

from __future__ import annotations

import re
from functools import lru_cache

from pydantic import BaseModel, Field, model_validator

from main.config.settings import get_settings

_HEX_COLOR_RE = re.compile(r"^#[0-9A-F]{6}$")
_STYLE_TOKEN_RE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
_RENDER_STATES = ("operational", "under_construction", "planned", "closed")


class TrainLineStyle(BaseModel):
    """Canonical styling identity for a train line."""

    line_code: str = Field(min_length=1)
    line_name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    color_hex: str
    identity_token: str

    @model_validator(mode="after")
    def _normalize_and_validate(self) -> TrainLineStyle:
        self.line_code = self.line_code.strip().upper()
        self.line_name = self.line_name.strip()
        self.aliases = _normalize_aliases(self.aliases)
        self.color_hex = self.color_hex.strip().upper()
        self.identity_token = self.identity_token.strip()

        if not self.line_code:
            raise ValueError("line_code must not be blank")
        if not self.line_name:
            raise ValueError("line_name must not be blank")
        if not _HEX_COLOR_RE.match(self.color_hex):
            raise ValueError(f"invalid color_hex '{self.color_hex}'")
        if not _STYLE_TOKEN_RE.match(self.identity_token):
            raise ValueError(f"invalid identity_token '{self.identity_token}'")
        return self


class TransportStyleCatalog(BaseModel):
    """Transport style contract owned by backend identity metadata."""

    version: str
    train_lines: list[TrainLineStyle]
    render_state_tokens: dict[str, str]
    station_marker_tokens: dict[str, str]

    @model_validator(mode="after")
    def _validate_contract(self) -> TransportStyleCatalog:
        version = self.version.strip()
        if not _STYLE_TOKEN_RE.match(version):
            raise ValueError("version must be a stable token-like identifier")
        self.version = version

        if not self.train_lines:
            raise ValueError("train_lines must include at least one line")

        seen_codes: set[str] = set()
        seen_aliases: set[str] = set()
        seen_identity_tokens: set[str] = set()
        for line in self.train_lines:
            if line.line_code in seen_codes:
                raise ValueError(f"duplicate line_code '{line.line_code}'")
            seen_codes.add(line.line_code)

            if line.identity_token in seen_identity_tokens:
                raise ValueError(f"duplicate identity_token '{line.identity_token}'")
            seen_identity_tokens.add(line.identity_token)

            for alias in line.aliases:
                if alias in seen_codes or alias in seen_aliases:
                    raise ValueError(f"ambiguous train line alias '{alias}'")
                seen_aliases.add(alias)

        for required_state in _RENDER_STATES:
            token = self.render_state_tokens.get(required_state)
            if token is None:
                raise ValueError(f"render_state_tokens missing '{required_state}'")
            if not _STYLE_TOKEN_RE.match(token):
                raise ValueError(f"invalid render state token '{token}'")

        if not self.station_marker_tokens:
            raise ValueError("station_marker_tokens must not be empty")
        for marker_kind, token in self.station_marker_tokens.items():
            normalized_marker_kind = marker_kind.strip()
            if not normalized_marker_kind:
                raise ValueError("station marker key must not be blank")
            if not _STYLE_TOKEN_RE.match(token):
                raise ValueError(f"invalid station marker token '{token}'")

        return self


def _normalize_aliases(aliases: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for alias in aliases:
        normalized = alias.strip().upper()
        if not normalized or normalized in seen:
            continue
        ordered.append(normalized)
        seen.add(normalized)
    return ordered


@lru_cache(maxsize=1)
def get_transport_style_catalog() -> TransportStyleCatalog:
    """Return the canonical transport style contract from backend config."""
    raw = get_settings().transport_styles_config
    if not raw:
        raise ValueError("config/transport_styles.yaml is missing or empty")
    return TransportStyleCatalog.model_validate(raw)


@lru_cache(maxsize=1)
def _line_indexes() -> tuple[dict[str, TrainLineStyle], dict[str, str]]:
    catalog = get_transport_style_catalog()
    by_code: dict[str, TrainLineStyle] = {}
    alias_to_code: dict[str, str] = {}
    for line in catalog.train_lines:
        by_code[line.line_code] = line
        alias_to_code[line.line_code] = line.line_code
        for alias in line.aliases:
            alias_to_code[alias] = line.line_code
    return by_code, alias_to_code


def canonical_train_line_code(raw_line_code: str) -> str | None:
    """Canonicalize train line identity to a known line code."""
    normalized = raw_line_code.strip().upper()
    if not normalized:
        return None
    by_code, alias_to_code = _line_indexes()
    canonical = alias_to_code.get(normalized)
    if canonical is None or canonical not in by_code:
        return None
    return canonical


def resolve_train_line_style(raw_line_code: str) -> TrainLineStyle | None:
    """Resolve canonical style metadata for a train line code or alias."""
    canonical = canonical_train_line_code(raw_line_code)
    if canonical is None:
        return None
    by_code, _alias_to_code = _line_indexes()
    return by_code.get(canonical)
