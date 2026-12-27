"""Canonical amenity reconciliation with temporal versioning.

This module reconciles source-level amenity snapshots into canonical,
valid-time versions. It supports:

- deterministic source-row matching keys
- source-precedence conflict resolution
- validity-window rollover on material changes
- state-of-world closure for assets removed from authoritative sources
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from main.config.logging import get_logger

logger = get_logger(__name__, service="geodata_reconciliation")

LifecycleStatus = Literal[
    "operational",
    "under_construction",
    "planned",
    "closed",
]
RawAuditValue = str | int | float | bool | None

_DEFAULT_SOURCE_PRIORITY = 1_000
_NAME_WHITESPACE_RE = re.compile(r"\s+")
_COORDINATE_PRECISION = 5


@dataclass(frozen=True, slots=True)
class SourceAmenityRecord:
    """One amenity row from an upstream source snapshot."""

    source_system: str
    source_reference: str
    facility_family: str
    facility_type: str
    name: str
    lat: float
    lon: float
    status: LifecycleStatus
    raw_values: Mapping[str, RawAuditValue] = field(default_factory=dict)
    match_key: str | None = None


@dataclass(slots=True)
class CanonicalAmenityVersion:
    """Canonical amenity state valid for a specific effective window."""

    amenity_id: str
    match_key: str
    facility_family: str
    facility_type: str
    name: str
    lat: float
    lon: float
    status: LifecycleStatus
    effective_from: date
    effective_to: date | None = None

    def is_active_on(self, as_of: date) -> bool:
        """Return whether this version is active for the given date."""
        if self.effective_from > as_of:
            return False
        if self.effective_to is None:
            return True
        return self.effective_to > as_of


@dataclass(frozen=True, slots=True)
class AmenitySourceAudit:
    """Auditable mapping from source rows to canonical amenity IDs."""

    amenity_id: str
    match_key: str
    source_system: str
    source_reference: str
    observed_at: date
    selected_for_canonical: bool
    raw_values: dict[str, RawAuditValue]


@dataclass(slots=True)
class AmenityReconciliationState:
    """Current canonical versions plus source-level reconciliation audit."""

    versions: list[CanonicalAmenityVersion] = field(default_factory=list)
    source_audits: list[AmenitySourceAudit] = field(default_factory=list)

    def active_versions(self, as_of: date) -> dict[str, CanonicalAmenityVersion]:
        """Return currently active versions keyed by amenity ID."""
        active: dict[str, CanonicalAmenityVersion] = {}
        for version in sorted(self.versions, key=lambda row: (row.amenity_id, row.effective_from)):
            if version.is_active_on(as_of):
                active[version.amenity_id] = version
        return active


@dataclass(frozen=True, slots=True)
class SourcePrecedencePolicy:
    """Field conflict resolution and authoritative-source ownership rules."""

    source_priority: Mapping[str, int] = field(default_factory=dict)
    authoritative_sources: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def government_first(
        cls,
        authoritative_sources: Sequence[str],
        source_priority: Mapping[str, int] | None = None,
    ) -> SourcePrecedencePolicy:
        """Create a policy that prioritizes configured government sources."""
        normalized_authoritative = frozenset(
            source.strip().lower() for source in authoritative_sources
        )
        normalized_priority: dict[str, int] = {}
        if source_priority:
            normalized_priority = {
                source.strip().lower(): rank
                for source, rank in source_priority.items()
            }
        return cls(
            source_priority=normalized_priority,
            authoritative_sources=normalized_authoritative,
        )

    def rank(self, source_system: str) -> tuple[int, str]:
        """Return deterministic precedence ordering for a source system."""
        normalized = source_system.strip().lower()
        if normalized in self.source_priority:
            return (self.source_priority[normalized], normalized)
        if normalized in self.authoritative_sources:
            return (0, normalized)
        return (_DEFAULT_SOURCE_PRIORITY, normalized)


def build_match_key(record: SourceAmenityRecord) -> str:
    """Build a deterministic reconciliation key for a source amenity row."""
    if record.match_key:
        return record.match_key.strip().lower()

    normalized_name = _NAME_WHITESPACE_RE.sub(" ", record.name.strip().lower())
    return (
        f"{record.facility_type.strip().lower()}|"
        f"{normalized_name}|"
        f"{_normalized_coordinate(record.lat):.{_COORDINATE_PRECISION}f}|"
        f"{_normalized_coordinate(record.lon):.{_COORDINATE_PRECISION}f}"
    )


def reconcile_amenity_snapshot(
    snapshot_records: Sequence[SourceAmenityRecord],
    *,
    as_of: date,
    current_state: AmenityReconciliationState | None = None,
    precedence: SourcePrecedencePolicy | None = None,
) -> AmenityReconciliationState:
    """Reconcile a single source snapshot into canonical amenity state."""
    policy = precedence or SourcePrecedencePolicy.government_first(())
    state = _clone_state(current_state)

    grouped_by_key: dict[str, list[SourceAmenityRecord]] = defaultdict(list)
    for record in snapshot_records:
        grouped_by_key[build_match_key(record)].append(record)

    prior_authoritative_keys = {
        audit.match_key
        for audit in state.source_audits
        if audit.source_system.strip().lower() in policy.authoritative_sources
    }

    authoritative_keys_in_snapshot = {
        match_key
        for match_key, records in grouped_by_key.items()
        if any(
            record.source_system.strip().lower() in policy.authoritative_sources
            for record in records
        )
    }

    active_by_id = state.active_versions(as_of)

    for match_key in sorted(grouped_by_key):
        records = grouped_by_key[match_key]
        had_authoritative_before = match_key in prior_authoritative_keys
        has_authoritative_now = match_key in authoritative_keys_in_snapshot

        # State-of-world mode for authoritative plans:
        # if a facility was previously authoritative but no longer appears in
        # authoritative data, we close it out instead of retaining fallback rows.
        if had_authoritative_before and not has_authoritative_now:
            continue

        ranked_records = sorted(
            records,
            key=lambda record: (
                policy.rank(record.source_system),
                record.source_reference.strip().lower(),
            ),
        )

        selected = ranked_records[0]
        amenity_id = _amenity_id_from_match_key(match_key)
        existing_active = active_by_id.get(amenity_id)

        if existing_active is None:
            new_version = _new_version(amenity_id, match_key, selected, as_of)
            state.versions.append(new_version)
            active_by_id[amenity_id] = new_version
        elif _version_materially_changed(existing_active, selected):
            if existing_active.effective_from == as_of:
                _overwrite_version(existing_active, selected)
            else:
                existing_active.effective_to = as_of
                replacement = _new_version(amenity_id, match_key, selected, as_of)
                state.versions.append(replacement)
                active_by_id[amenity_id] = replacement

        for index, source_record in enumerate(ranked_records):
            audit = AmenitySourceAudit(
                amenity_id=amenity_id,
                match_key=match_key,
                source_system=source_record.source_system.strip().lower(),
                source_reference=source_record.source_reference,
                observed_at=as_of,
                selected_for_canonical=index == 0,
                raw_values=_build_raw_audit_values(source_record),
            )
            _upsert_source_audit(state.source_audits, audit)

    # Close active rows removed from authoritative snapshots.
    for version in state.active_versions(as_of).values():
        had_authoritative_before = version.match_key in prior_authoritative_keys
        has_authoritative_now = version.match_key in authoritative_keys_in_snapshot
        if had_authoritative_before and not has_authoritative_now:
            version.effective_to = as_of

    logger.info(
        "amenity_snapshot_reconciled",
        as_of=as_of.isoformat(),
        input_rows=len(snapshot_records),
        canonical_versions=len(state.versions),
        source_audits=len(state.source_audits),
    )
    return state


def _amenity_id_from_match_key(match_key: str) -> str:
    """Derive a stable canonical amenity ID from the reconciliation key."""
    return hashlib.sha256(match_key.encode("utf-8")).hexdigest()[:24]


def _build_raw_audit_values(record: SourceAmenityRecord) -> dict[str, RawAuditValue]:
    values: dict[str, RawAuditValue] = {
        "name": record.name,
        "lat": record.lat,
        "lon": record.lon,
        "status": record.status,
        "facility_family": record.facility_family,
        "facility_type": record.facility_type,
    }
    values.update(dict(record.raw_values))
    return values


def _clone_state(
    current_state: AmenityReconciliationState | None,
) -> AmenityReconciliationState:
    if current_state is None:
        return AmenityReconciliationState()

    return AmenityReconciliationState(
        versions=[
            CanonicalAmenityVersion(
                amenity_id=version.amenity_id,
                match_key=version.match_key,
                facility_family=version.facility_family,
                facility_type=version.facility_type,
                name=version.name,
                lat=version.lat,
                lon=version.lon,
                status=version.status,
                effective_from=version.effective_from,
                effective_to=version.effective_to,
            )
            for version in current_state.versions
        ],
        source_audits=list(current_state.source_audits),
    )


def _new_version(
    amenity_id: str,
    match_key: str,
    source_record: SourceAmenityRecord,
    as_of: date,
) -> CanonicalAmenityVersion:
    return CanonicalAmenityVersion(
        amenity_id=amenity_id,
        match_key=match_key,
        facility_family=source_record.facility_family,
        facility_type=source_record.facility_type,
        name=source_record.name,
        lat=source_record.lat,
        lon=source_record.lon,
        status=source_record.status,
        effective_from=as_of,
        effective_to=None,
    )


def _overwrite_version(
    version: CanonicalAmenityVersion,
    source_record: SourceAmenityRecord,
) -> None:
    version.facility_family = source_record.facility_family
    version.facility_type = source_record.facility_type
    version.name = source_record.name
    version.lat = source_record.lat
    version.lon = source_record.lon
    version.status = source_record.status


def _version_materially_changed(
    current: CanonicalAmenityVersion,
    source_record: SourceAmenityRecord,
) -> bool:
    return (
        current.facility_family != source_record.facility_family
        or current.facility_type != source_record.facility_type
        or current.name != source_record.name
        or _normalized_coordinate(current.lat) != _normalized_coordinate(source_record.lat)
        or _normalized_coordinate(current.lon) != _normalized_coordinate(source_record.lon)
        or current.status != source_record.status
    )


def _normalized_coordinate(value: float) -> float:
    return round(value, _COORDINATE_PRECISION)


def _upsert_source_audit(
    audits: list[AmenitySourceAudit],
    audit: AmenitySourceAudit,
) -> None:
    for index, existing in enumerate(audits):
        if (
            existing.amenity_id == audit.amenity_id
            and existing.source_system == audit.source_system
            and existing.source_reference == audit.source_reference
            and existing.observed_at == audit.observed_at
        ):
            audits[index] = audit
            return
    audits.append(audit)
