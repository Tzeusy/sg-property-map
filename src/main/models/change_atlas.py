"""PostgreSQL/PostGIS persistence models for the Singapore Change Atlas."""

# ruff: noqa: E501  -- SQL check expressions remain readable as atomic strings.

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKBElement
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import DATERANGE, JSONB, TSTZRANGE, ExcludeConstraint, Range
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base

LIFECYCLE = "'concept','study','announced','tender_scheduled','tender_open','awarded','under_construction','operational','delayed','cancelled','superseded'"
PRECISION = "'date','month','quarter','year','decade','unknown'"
TIMING = "'bounded','unscheduled','unknown'"
FAMILY = "'point','line','polygon','non_spatial'"
METHOD = "'official_gis','official_coordinate','matched_official_parcel','geocoded','digitised','derived'"
REVIEW = "'not_required','proposed','validation_failed','needs_review','approved'"


class ChangeAtlasSourceRelease(Base):
    __tablename__ = "change_atlas_source_releases"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    official_release_id: Mapped[str] = mapped_column(String, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_length: Mapped[int] = mapped_column(BigInteger, nullable=False)
    media_type: Mapped[str] = mapped_column(String, nullable=False)
    artifact_reference: Mapped[str] = mapped_column(String, nullable=False)
    retention_mode: Mapped[str] = mapped_column(String, nullable=False)
    schema_revision: Mapped[str] = mapped_column(String, nullable=False)
    schema_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    adapter_version: Mapped[str] = mapped_column(String, nullable=False)
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_effective_period: Mapped[Range[date] | None] = mapped_column(DATERANGE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    observations: Mapped[list[ChangeAtlasFetchObservation]] = relationship(
        back_populates="source_release"
    )
    version_links: Mapped[list[ChangeAtlasEventVersionSource]] = relationship(
        back_populates="source_release"
    )
    versions: Mapped[list[ChangeAtlasEventVersion]] = relationship(
        secondary="change_atlas_event_version_sources",
        back_populates="source_releases",
        viewonly=True,
    )
    planning_parcels: Mapped[list[ChangeAtlasPlanningParcelVersion]] = relationship(
        back_populates="source_release"
    )

    __table_args__ = (
        CheckConstraint(
            "source_id <> '' AND official_release_id <> '' AND schema_revision <> '' AND adapter_version <> ''",
            name="ck_change_atlas_source_releases_identity_fields",
        ),
        CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_change_atlas_source_releases_sha256"
        ),
        CheckConstraint("byte_length >= 0", name="ck_change_atlas_source_releases_byte_length"),
        CheckConstraint("media_type <> ''", name="ck_change_atlas_source_releases_media_type"),
        CheckConstraint(
            "artifact_reference <> ''", name="ck_change_atlas_source_releases_artifact_reference"
        ),
        CheckConstraint(
            "retention_mode IN ('redistributable_exact_bytes','operator_restricted_exact_bytes','metadata_only')",
            name="ck_change_atlas_source_releases_retention_mode",
        ),
        CheckConstraint(
            "schema_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_source_releases_schema_fingerprint",
        ),
        CheckConstraint(
            "source_effective_period IS NULL OR (NOT isempty(source_effective_period) AND lower_inc(source_effective_period) AND NOT upper_inc(source_effective_period))",
            name="ck_ca_source_release_source_effective_period_canonical",
        ),
        UniqueConstraint(
            "source_id", "content_sha256", name="uq_change_atlas_source_releases_identity"
        ),
        UniqueConstraint("id", "source_id", name="uq_change_atlas_source_releases_id_source"),
        Index(
            "ix_change_atlas_source_releases_source_published", "source_id", "source_published_at"
        ),
        Index(
            "ix_change_atlas_source_releases_official_release",
            "source_id",
            "official_release_id",
        ),
    )


class ChangeAtlasFetchObservation(Base):
    __tablename__ = "change_atlas_fetch_observations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    observation_key: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    source_release_id: Mapped[int | None] = mapped_column(BigInteger)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    requested_url: Mapped[str] = mapped_column(String, nullable=False)
    final_url: Mapped[str | None] = mapped_column(String)
    http_status: Mapped[int | None] = mapped_column(Integer)
    response_byte_length: Mapped[int | None] = mapped_column(BigInteger)
    etag: Mapped[str | None] = mapped_column(String)
    last_modified: Mapped[str | None] = mapped_column(String)
    adapter_version: Mapped[str] = mapped_column(String, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(Text)

    source_release: Mapped[ChangeAtlasSourceRelease | None] = relationship(
        back_populates="observations", foreign_keys=[source_release_id, source_id]
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_fetch_observation_release_source",
        ),
        CheckConstraint(
            "observation_key <> '' AND source_id <> '' AND requested_url <> '' AND adapter_version <> ''",
            name="ck_change_atlas_fetch_observations_nonempty",
        ),
        CheckConstraint(
            "outcome IN ('success','not_modified','failure')",
            name="ck_change_atlas_fetch_observations_outcome",
        ),
        CheckConstraint(
            "(outcome = 'success' AND http_status IS NOT NULL AND http_status BETWEEN 200 AND 299 AND source_release_id IS NOT NULL AND final_url IS NOT NULL AND response_byte_length IS NOT NULL AND response_byte_length >= 0 AND error_code IS NULL AND error_message IS NULL) OR (outcome = 'not_modified' AND http_status IS NOT NULL AND http_status = 304 AND source_release_id IS NOT NULL AND final_url IS NOT NULL AND response_byte_length IS NOT NULL AND response_byte_length >= 0 AND error_code IS NULL AND error_message IS NULL) OR (outcome = 'failure' AND source_release_id IS NULL AND error_message IS NOT NULL)",
            name="ck_change_atlas_fetch_observations_coherence",
        ),
        CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599",
            name="ck_change_atlas_fetch_observations_http_status",
        ),
        UniqueConstraint("observation_key", name="uq_change_atlas_fetch_observations_key"),
        UniqueConstraint(
            "id",
            "source_release_id",
            "source_id",
            name="uq_change_atlas_fetch_observations_lineage",
        ),
        Index("ix_change_atlas_fetch_observations_release", "source_release_id", "observed_at"),
        Index("ix_change_atlas_fetch_observations_source", "source_id", "observed_at"),
    )


class ChangeAtlasEvent(Base):
    __tablename__ = "change_atlas_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_key: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    versions: Mapped[list[ChangeAtlasEventVersion]] = relationship(back_populates="event")

    __table_args__ = (
        CheckConstraint(
            "event_key <> '' AND category <> ''", name="ck_change_atlas_events_nonempty"
        ),
        UniqueConstraint("event_key", name="uq_change_atlas_events_event_key"),
    )


class ChangeAtlasEventVersion(Base):
    __tablename__ = "change_atlas_event_versions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("change_atlas_events.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    owner_code: Mapped[str] = mapped_column(String, nullable=False)
    owner_name: Mapped[str] = mapped_column(String, nullable=False)
    limitations: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    lifecycle_state: Mapped[str] = mapped_column(String, nullable=False)
    raw_lifecycle_state: Mapped[str] = mapped_column(String, nullable=False)
    commitment: Mapped[str] = mapped_column(String, nullable=False)
    commitment_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    source_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    date_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    geometry_family: Mapped[str] = mapped_column(String, nullable=False)
    timing_state: Mapped[str] = mapped_column(String, nullable=False)
    date_precision: Mapped[str] = mapped_column(String, nullable=False)
    delivery_period: Mapped[Range[date] | None] = mapped_column(DATERANGE)
    effective_period: Mapped[Range[date]] = mapped_column(DATERANGE, nullable=False)
    knowledge_period: Mapped[Range[datetime]] = mapped_column(TSTZRANGE, nullable=False)
    public_activation_period: Mapped[Range[datetime] | None] = mapped_column(TSTZRANGE)
    source_published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_state: Mapped[str] = mapped_column(String, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supersedes_version_id: Mapped[int | None] = mapped_column(BigInteger)
    capacity: Mapped[float | None] = mapped_column(Float)
    capacity_unit: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    event: Mapped[ChangeAtlasEvent] = relationship(
        back_populates="versions", foreign_keys=[event_id]
    )
    source_links: Mapped[list[ChangeAtlasEventVersionSource]] = relationship(
        back_populates="event_version",
        foreign_keys="ChangeAtlasEventVersionSource.event_version_id",
    )
    source_releases: Mapped[list[ChangeAtlasSourceRelease]] = relationship(
        secondary="change_atlas_event_version_sources", back_populates="versions", viewonly=True
    )
    milestones: Mapped[list[ChangeAtlasMilestone]] = relationship(back_populates="event_version")
    relationships: Mapped[list[ChangeAtlasEventRelationship]] = relationship(
        back_populates="event_version", foreign_keys="ChangeAtlasEventRelationship.event_version_id"
    )
    geometries: Mapped[list[ChangeAtlasGeometryVersion]] = relationship(
        back_populates="event_version", foreign_keys="ChangeAtlasGeometryVersion.event_version_id"
    )
    supersedes: Mapped[ChangeAtlasEventVersion | None] = relationship(
        remote_side=[id], foreign_keys=[supersedes_version_id]
    )

    __table_args__ = (
        CheckConstraint(
            "version_number > 0 AND title <> '' AND owner_code <> '' AND owner_name <> '' AND raw_lifecycle_state <> '' AND commitment <> ''",
            name="ck_change_atlas_event_versions_nonempty",
        ),
        CheckConstraint(
            "jsonb_typeof(limitations) = 'object'",
            name="ck_change_atlas_event_versions_limitations",
        ),
        CheckConstraint(
            f"lifecycle_state IN ({LIFECYCLE})", name="ck_change_atlas_event_versions_lifecycle"
        ),
        CheckConstraint(
            f"date_precision IN ({PRECISION})", name="ck_change_atlas_event_versions_precision"
        ),
        CheckConstraint(
            f"timing_state IN ({TIMING})", name="ck_change_atlas_event_versions_timing"
        ),
        CheckConstraint(
            f"geometry_family IN ({FAMILY})", name="ck_change_atlas_event_versions_geometry_family"
        ),
        CheckConstraint(
            f"review_state IN ({REVIEW})", name="ck_change_atlas_event_versions_review"
        ),
        CheckConstraint(
            "commitment_confidence BETWEEN 0 AND 1 AND source_confidence BETWEEN 0 AND 1 AND date_confidence BETWEEN 0 AND 1",
            name="ck_change_atlas_event_versions_confidence",
        ),
        CheckConstraint(
            "(timing_state = 'bounded' AND delivery_period IS NOT NULL AND NOT lower_inf(delivery_period) AND NOT upper_inf(delivery_period) AND date_precision <> 'unknown') OR (timing_state IN ('unscheduled','unknown') AND delivery_period IS NULL AND date_precision = 'unknown')",
            name="ck_change_atlas_event_versions_timing_coherence",
        ),
        CheckConstraint(
            "(review_state = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND accepted_at IS NOT NULL) OR (review_state = 'not_required' AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NOT NULL) OR (review_state IN ('proposed','validation_failed','needs_review') AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NULL)",
            name="ck_change_atlas_event_versions_review_coherence",
        ),
        CheckConstraint(
            "accepted_at IS NULL OR source_published_at IS NULL OR accepted_at >= source_published_at",
            name="ck_change_atlas_event_versions_acceptance_after_source",
        ),
        CheckConstraint(
            "reviewed_at IS NULL OR accepted_at IS NULL OR accepted_at >= reviewed_at",
            name="ck_change_atlas_event_versions_acceptance_after_review",
        ),
        CheckConstraint(
            "review_state NOT IN ('approved','not_required') OR lower(knowledge_period) >= accepted_at",
            name="ck_change_atlas_event_versions_knowledge_after_acceptance",
        ),
        CheckConstraint(
            "public_activation_period IS NULL OR (accepted_at IS NOT NULL AND lower(public_activation_period) >= accepted_at AND lower(public_activation_period) >= lower(knowledge_period))",
            name="ck_change_atlas_event_versions_public_chronology",
        ),
        CheckConstraint(
            "(capacity IS NULL AND capacity_unit IS NULL) OR (capacity IS NOT NULL AND capacity >= 0 AND capacity_unit IS NOT NULL AND capacity_unit <> '')",
            name="ck_change_atlas_event_versions_capacity",
        ),
        CheckConstraint(
            "supersedes_version_id IS NULL OR supersedes_version_id <> id",
            name="ck_change_atlas_event_versions_supersedes_nonself",
        ),
        ForeignKeyConstraint(
            ["supersedes_version_id", "event_id"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.event_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_event_versions_supersedes_same_event",
        ),
        CheckConstraint(
            "delivery_period IS NULL OR (NOT isempty(delivery_period) AND lower_inc(delivery_period) AND NOT upper_inc(delivery_period))",
            name="ck_ca_event_version_delivery_period_canonical",
        ),
        CheckConstraint(
            "NOT isempty(effective_period) AND lower_inc(effective_period) AND NOT upper_inc(effective_period)",
            name="ck_ca_event_version_effective_period_canonical",
        ),
        CheckConstraint(
            "NOT isempty(knowledge_period) AND lower_inc(knowledge_period) AND NOT upper_inc(knowledge_period)",
            name="ck_ca_event_version_knowledge_period_canonical",
        ),
        CheckConstraint(
            "public_activation_period IS NULL OR (NOT isempty(public_activation_period) AND lower_inc(public_activation_period) AND NOT upper_inc(public_activation_period))",
            name="ck_ca_event_version_public_activation_period_canonical",
        ),
        UniqueConstraint(
            "event_id", "version_number", name="uq_change_atlas_event_versions_event_version"
        ),
        UniqueConstraint("id", "event_id", name="uq_change_atlas_event_versions_id_event"),
        UniqueConstraint("id", "geometry_family", name="uq_change_atlas_event_versions_id_family"),
        Index(
            "ix_change_atlas_event_versions_knowledge_gist",
            "knowledge_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_event_versions_effective_gist",
            "effective_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_event_versions_public_gist",
            "public_activation_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_event_versions_asof",
            "event_id",
            "review_state",
            "accepted_at",
            "source_published_at",
        ),
        ExcludeConstraint(
            ("event_id", "="),
            ("knowledge_period", "&&"),
            name="ex_change_atlas_event_versions_canonical_knowledge",
            using="gist",
            where=text("review_state IN ('approved','not_required') AND accepted_at IS NOT NULL"),
        ),
    )


class ChangeAtlasEventVersionSource(Base):
    __tablename__ = "change_atlas_event_version_sources"

    event_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_event_versions.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    source_release_id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
    )
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    fetch_observation_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    evidence_locator: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    event_version: Mapped[ChangeAtlasEventVersion] = relationship(
        back_populates="source_links", foreign_keys=[event_version_id]
    )
    source_release: Mapped[ChangeAtlasSourceRelease] = relationship(
        back_populates="version_links", foreign_keys=[source_release_id, source_id]
    )
    fetch_observation: Mapped[ChangeAtlasFetchObservation] = relationship(
        foreign_keys=[fetch_observation_id, source_release_id, source_id], viewonly=True
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_ca_event_version_source_release",
        ),
        ForeignKeyConstraint(
            ["fetch_observation_id", "source_release_id", "source_id"],
            [
                "change_atlas_fetch_observations.id",
                "change_atlas_fetch_observations.source_release_id",
                "change_atlas_fetch_observations.source_id",
            ],
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
            name="fk_ca_event_version_source_observation",
        ),
        CheckConstraint(
            "source_id <> '' AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_ca_event_version_sources_evidence",
        ),
        UniqueConstraint(
            "event_version_id",
            "source_release_id",
            "source_id",
            "fetch_observation_id",
            name="uq_ca_event_version_sources_lineage",
        ),
        Index(
            "ix_change_atlas_event_version_sources_release", "source_release_id", "event_version_id"
        ),
        Index(
            "ix_change_atlas_event_version_sources_observation",
            "fetch_observation_id",
            "event_version_id",
        ),
    )


class ChangeAtlasMilestone(Base):
    __tablename__ = "change_atlas_milestones"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_event_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    milestone_type: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    timing_state: Mapped[str] = mapped_column(String, nullable=False)
    date_precision: Mapped[str] = mapped_column(String, nullable=False)
    delivery_period: Mapped[Range[date] | None] = mapped_column(DATERANGE)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)

    event_version: Mapped[ChangeAtlasEventVersion] = relationship(back_populates="milestones")

    __table_args__ = (
        CheckConstraint(
            "milestone_type <> '' AND label <> '' AND sequence >= 0",
            name="ck_change_atlas_milestones_nonempty",
        ),
        CheckConstraint(
            f"timing_state IN ({TIMING}) AND date_precision IN ({PRECISION})",
            name="ck_change_atlas_milestones_taxonomy",
        ),
        CheckConstraint(
            "(timing_state = 'bounded' AND delivery_period IS NOT NULL AND NOT lower_inf(delivery_period) AND NOT upper_inf(delivery_period) AND date_precision <> 'unknown') OR (timing_state IN ('unscheduled','unknown') AND delivery_period IS NULL AND date_precision = 'unknown')",
            name="ck_change_atlas_milestones_timing_coherence",
        ),
        CheckConstraint(
            "delivery_period IS NULL OR (NOT isempty(delivery_period) AND lower_inc(delivery_period) AND NOT upper_inc(delivery_period))",
            name="ck_ca_milestone_delivery_period_canonical",
        ),
        UniqueConstraint(
            "event_version_id", "sequence", name="uq_change_atlas_milestones_sequence"
        ),
    )


class ChangeAtlasEventRelationship(Base):
    __tablename__ = "change_atlas_event_relationships"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_version_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_event_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    target_event_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("change_atlas_events.id", ondelete="RESTRICT"), nullable=False
    )
    relationship_type: Mapped[str] = mapped_column(String, nullable=False)

    event_version: Mapped[ChangeAtlasEventVersion] = relationship(
        back_populates="relationships", foreign_keys=[event_version_id]
    )
    target_event: Mapped[ChangeAtlasEvent] = relationship(foreign_keys=[target_event_id])

    __table_args__ = (
        ForeignKeyConstraint(
            ["event_version_id", "source_event_id"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.event_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_relationships_version_source",
        ),
        CheckConstraint(
            "source_event_id <> target_event_id", name="ck_change_atlas_event_relationships_nonself"
        ),
        CheckConstraint("relationship_type <> ''", name="ck_change_atlas_event_relationships_type"),
        UniqueConstraint(
            "event_version_id",
            "target_event_id",
            "relationship_type",
            name="uq_change_atlas_event_relationships_identity",
        ),
    )


class ChangeAtlasGeometryVersion(Base):
    __tablename__ = "change_atlas_geometry_versions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event_version_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_release_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    fetch_observation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    evidence_locator: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    plan_version: Mapped[str] = mapped_column(String, nullable=False)
    source_crs_epsg: Mapped[int] = mapped_column(Integer, nullable=False)
    geometry_family: Mapped[str] = mapped_column(String, nullable=False)
    geometry_role: Mapped[str] = mapped_column(String, nullable=False)
    geometry_method: Mapped[str] = mapped_column(String, nullable=False)
    evidence_class: Mapped[str] = mapped_column(
        String, nullable=False, server_default=text("'official'")
    )
    geometry_precision: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    source_map_reference: Mapped[str | None] = mapped_column(String)
    control_point_count: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    positional_accuracy_m: Mapped[float | None] = mapped_column(Float)
    validation_results: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        server_default=text(
            "jsonb_build_object('singapore_bounds','legacy_unverified','crs','pass','topology','pass','source_linkage','pass')"
        ),
    )
    supersedes_geometry_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_geometry_versions.id", ondelete="RESTRICT"),
    )
    review_state: Mapped[str] = mapped_column(String, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    effective_period: Mapped[Range[date]] = mapped_column(DATERANGE, nullable=False)
    knowledge_period: Mapped[Range[datetime]] = mapped_column(TSTZRANGE, nullable=False)
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("GEOMETRY", srid=4326, spatial_index=False), nullable=False
    )

    event_version: Mapped[ChangeAtlasEventVersion] = relationship(
        back_populates="geometries", foreign_keys=[event_version_id]
    )
    supersedes: Mapped[ChangeAtlasGeometryVersion | None] = relationship(
        remote_side=[id], foreign_keys=[supersedes_geometry_id]
    )
    review_decision: Mapped[ChangeAtlasGeometryReviewDecision | None] = relationship(
        back_populates="geometry_version", uselist=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["event_version_id", "geometry_family"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.geometry_family"],
            ondelete="RESTRICT",
            name="fk_change_atlas_geometry_versions_event_family",
        ),
        ForeignKeyConstraint(
            ["event_version_id", "source_release_id", "source_id", "fetch_observation_id"],
            [
                "change_atlas_event_version_sources.event_version_id",
                "change_atlas_event_version_sources.source_release_id",
                "change_atlas_event_version_sources.source_id",
                "change_atlas_event_version_sources.fetch_observation_id",
            ],
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
            name="fk_ca_geometry_version_source_lineage",
        ),
        CheckConstraint(
            "source_id <> '' AND plan_version <> '' AND source_crs_epsg > 0 AND geometry_role <> '' AND geometry_precision <> '' AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_change_atlas_geometry_versions_nonempty",
        ),
        CheckConstraint(
            "geometry_family IN ('point','line','polygon')",
            name="ck_change_atlas_geometry_versions_family",
        ),
        CheckConstraint(
            f"geometry_method IN ({METHOD})", name="ck_change_atlas_geometry_versions_method"
        ),
        CheckConstraint(
            "(evidence_class = 'official' AND geometry_method IN ('official_gis','official_coordinate')) OR (evidence_class = 'derived' AND geometry_method IN ('matched_official_parcel','geocoded','digitised','derived'))",
            name="ck_ca_geometry_evidence_class_method",
        ),
        CheckConstraint(
            "evidence_class = 'official' OR review_state <> 'not_required'",
            name="ck_ca_geometry_derived_requires_review",
        ),
        CheckConstraint(
            f"review_state IN ({REVIEW})", name="ck_change_atlas_geometry_versions_review"
        ),
        CheckConstraint(
            "confidence BETWEEN 0 AND 1", name="ck_change_atlas_geometry_versions_confidence"
        ),
        CheckConstraint(
            "(review_state = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND accepted_at IS NOT NULL) OR (review_state = 'not_required' AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NOT NULL) OR (review_state IN ('proposed','validation_failed','needs_review') AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NULL)",
            name="ck_change_atlas_geometry_versions_review_coherence",
        ),
        CheckConstraint(
            "reviewed_at IS NULL OR accepted_at IS NULL OR accepted_at >= reviewed_at",
            name="ck_change_atlas_geometry_versions_chronology",
        ),
        CheckConstraint(
            "review_state NOT IN ('approved','not_required') OR lower(knowledge_period) >= accepted_at",
            name="ck_change_atlas_geometry_versions_knowledge_after_acceptance",
        ),
        CheckConstraint(
            "(geometry_family = 'point' AND GeometryType(geometry) IN ('POINT','MULTIPOINT')) OR (geometry_family = 'line' AND GeometryType(geometry) IN ('LINESTRING','MULTILINESTRING')) OR (geometry_family = 'polygon' AND GeometryType(geometry) IN ('POLYGON','MULTIPOLYGON'))",
            name="ck_change_atlas_geometry_versions_type",
        ),
        CheckConstraint(
            "NOT ST_IsEmpty(geometry) AND ST_CoordDim(geometry) = 2 AND ST_SRID(geometry) = 4326 AND ST_IsValid(geometry) AND ST_XMin(Box3D(geometry)) >= -180 AND ST_XMax(Box3D(geometry)) <= 180 AND ST_YMin(Box3D(geometry)) >= -90 AND ST_YMax(Box3D(geometry)) <= 90",
            name="ck_change_atlas_geometry_versions_valid_wgs84",
        ),
        CheckConstraint(
            "ST_XMin(Box3D(geometry)) >= 103.5 AND ST_XMax(Box3D(geometry)) <= 104.5 AND ST_YMin(Box3D(geometry)) >= 1.0 AND ST_YMax(Box3D(geometry)) <= 1.6",
            name="ck_ca_geometry_singapore_bounds",
        ),
        CheckConstraint(
            "control_point_count >= 0 AND (positional_accuracy_m IS NULL OR positional_accuracy_m > 0) AND jsonb_typeof(validation_results) = 'object' AND validation_results ?& ARRAY['singapore_bounds','crs','topology','source_linkage'] AND (evidence_class = 'official' OR (source_map_reference IS NOT NULL AND source_map_reference <> '' AND positional_accuracy_m IS NOT NULL)) AND (geometry_method <> 'digitised' OR control_point_count >= 3) AND (geometry_method <> 'geocoded' OR GeometryType(geometry) IN ('POINT','MULTIPOINT')) AND (supersedes_geometry_id IS NULL OR supersedes_geometry_id <> id)",
            name="ck_ca_geometry_derivation_evidence",
        ),
        CheckConstraint(
            "NOT isempty(effective_period) AND lower_inc(effective_period) AND NOT upper_inc(effective_period)",
            name="ck_ca_geometry_version_effective_period_canonical",
        ),
        CheckConstraint(
            "NOT isempty(knowledge_period) AND lower_inc(knowledge_period) AND NOT upper_inc(knowledge_period)",
            name="ck_ca_geometry_version_knowledge_period_canonical",
        ),
        ExcludeConstraint(
            ("event_version_id", "="),
            ("geometry_role", "="),
            ("knowledge_period", "&&"),
            name="ex_change_atlas_geometry_versions_canonical_role_knowledge",
            using="gist",
            where=text("review_state IN ('approved','not_required') AND accepted_at IS NOT NULL"),
        ),
        Index(
            "ix_change_atlas_geometry_versions_geometry_gist", "geometry", postgresql_using="gist"
        ),
        Index(
            "ix_change_atlas_geometry_versions_knowledge_gist",
            "knowledge_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_geometry_versions_effective_gist",
            "effective_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_geometry_versions_asof",
            "event_version_id",
            "review_state",
            "accepted_at",
        ),
        Index(
            "ix_change_atlas_geometry_versions_observation",
            "fetch_observation_id",
            "event_version_id",
        ),
        Index("ix_change_atlas_geometry_versions_supersedes", "supersedes_geometry_id"),
    )


class ChangeAtlasGeometryReviewDecision(Base):
    __tablename__ = "change_atlas_geometry_review_decisions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    geometry_version_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_geometry_versions.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    decision: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    candidate_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    geometry_version: Mapped[ChangeAtlasGeometryVersion] = relationship(
        back_populates="review_decision"
    )

    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' AND reviewer_role <> '' AND reason <> '' AND jsonb_typeof(candidate_snapshot) = 'object'",
            name="ck_ca_geometry_review_decision",
        ),
        UniqueConstraint(
            "geometry_version_id", name="uq_ca_geometry_review_decision_geometry"
        ),
        Index("ix_ca_geometry_review_decisions_reviewer", "reviewer_id", "decided_at"),
    )


class ChangeAtlasPlanningParcelVersion(Base):
    __tablename__ = "change_atlas_planning_parcel_versions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_release_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    fetch_observation_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    parcel_key: Mapped[str] = mapped_column(String, nullable=False)
    plan_version: Mapped[str] = mapped_column(String, nullable=False)
    land_use: Mapped[str] = mapped_column(String, nullable=False)
    source_crs_epsg: Mapped[int] = mapped_column(Integer, nullable=False)
    geometry_method: Mapped[str] = mapped_column(String, nullable=False)
    geometry_precision: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_locator: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    effective_period: Mapped[Range[date]] = mapped_column(DATERANGE, nullable=False)
    knowledge_period: Mapped[Range[datetime]] = mapped_column(TSTZRANGE, nullable=False)
    public_activation_period: Mapped[Range[datetime] | None] = mapped_column(TSTZRANGE)
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry("GEOMETRY", srid=4326, spatial_index=False), nullable=False
    )

    source_release: Mapped[ChangeAtlasSourceRelease] = relationship(
        back_populates="planning_parcels", foreign_keys=[source_release_id, source_id]
    )
    fetch_observation: Mapped[ChangeAtlasFetchObservation] = relationship(
        foreign_keys=[fetch_observation_id, source_release_id, source_id], viewonly=True
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_ca_planning_parcel_release",
        ),
        ForeignKeyConstraint(
            ["fetch_observation_id", "source_release_id", "source_id"],
            [
                "change_atlas_fetch_observations.id",
                "change_atlas_fetch_observations.source_release_id",
                "change_atlas_fetch_observations.source_id",
            ],
            ondelete="RESTRICT",
            deferrable=True,
            initially="DEFERRED",
            name="fk_ca_planning_parcel_observation",
        ),
        CheckConstraint(
            "source_id <> '' AND parcel_key <> '' AND plan_version <> '' AND land_use <> '' AND source_crs_epsg > 0 AND geometry_precision <> '' AND confidence BETWEEN 0 AND 1 AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_change_atlas_planning_parcel_nonempty",
        ),
        CheckConstraint(
            f"geometry_method IN ({METHOD})",
            name="ck_change_atlas_planning_parcel_method",
        ),
        CheckConstraint(
            "GeometryType(geometry) IN ('POLYGON','MULTIPOLYGON')",
            name="ck_change_atlas_planning_parcel_polygon",
        ),
        CheckConstraint(
            "NOT ST_IsEmpty(geometry) AND ST_CoordDim(geometry) = 2 AND ST_SRID(geometry) = 4326 AND ST_IsValid(geometry) AND ST_XMin(Box3D(geometry)) >= -180 AND ST_XMax(Box3D(geometry)) <= 180 AND ST_YMin(Box3D(geometry)) >= -90 AND ST_YMax(Box3D(geometry)) <= 90",
            name="ck_change_atlas_planning_parcel_valid_wgs84",
        ),
        CheckConstraint(
            "NOT isempty(effective_period) AND lower_inc(effective_period) AND NOT upper_inc(effective_period)",
            name="ck_ca_planning_parcel_effective_period_canonical",
        ),
        CheckConstraint(
            "NOT isempty(knowledge_period) AND lower_inc(knowledge_period) AND NOT upper_inc(knowledge_period)",
            name="ck_ca_planning_parcel_knowledge_period_canonical",
        ),
        CheckConstraint(
            "public_activation_period IS NULL OR (NOT isempty(public_activation_period) AND lower_inc(public_activation_period) AND NOT upper_inc(public_activation_period))",
            name="ck_ca_planning_parcel_public_activation_period_canonical",
        ),
        CheckConstraint(
            "public_activation_period IS NULL OR lower(public_activation_period) >= lower(knowledge_period)",
            name="ck_change_atlas_planning_parcel_public_chronology",
        ),
        UniqueConstraint(
            "source_release_id",
            "parcel_key",
            "plan_version",
            name="uq_change_atlas_planning_parcel_identity",
        ),
        Index("ix_change_atlas_planning_parcel_geometry_gist", "geometry", postgresql_using="gist"),
        Index(
            "ix_change_atlas_planning_parcel_knowledge_gist",
            "knowledge_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_planning_parcel_effective_gist",
            "effective_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_planning_parcel_public_gist",
            "public_activation_period",
            postgresql_using="gist",
        ),
        Index(
            "ix_change_atlas_planning_parcel_asof",
            "parcel_key",
            "plan_version",
            "source_release_id",
        ),
        Index(
            "ix_change_atlas_planning_parcel_observation",
            "fetch_observation_id",
            "source_release_id",
        ),
    )
