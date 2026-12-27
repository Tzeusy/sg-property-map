"""add Change Atlas bitemporal models

Revision ID: 6a7b8c9d0e1f
Revises: a9c8d7e6f5b4
Create Date: 2026-07-12
"""

# ruff: noqa: E501  -- SQL check expressions remain readable as atomic strings.

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6a7b8c9d0e1f"
down_revision: str | Sequence[str] | None = "a9c8d7e6f5b4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIFECYCLE = "'concept','study','announced','tender_scheduled','tender_open','awarded','under_construction','operational','delayed','cancelled','superseded'"
PRECISION = "'date','month','quarter','year','decade','unknown'"
TIMING = "'bounded','unscheduled','unknown'"
FAMILY = "'point','line','polygon','non_spatial'"
METHOD = "'official_gis','official_coordinate','matched_official_parcel','geocoded','digitised','derived'"
REVIEW = "'not_required','proposed','validation_failed','needs_review','approved'"


def _time_range_checks(
    column: str, prefix: str, *, nullable: bool = False
) -> list[sa.CheckConstraint]:
    guard = f"{column} IS NULL OR " if nullable else ""
    return [
        sa.CheckConstraint(
            f"{guard}(NOT isempty({column}) AND lower_inc({column}) AND NOT upper_inc({column}))",
            name=f"ck_{prefix}_{column}_canonical",
        )
    ]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")

    op.create_table(
        "change_atlas_source_releases",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("official_release_id", sa.String(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("byte_length", sa.BigInteger(), nullable=False),
        sa.Column("media_type", sa.String(), nullable=False),
        sa.Column("artifact_reference", sa.String(), nullable=False),
        sa.Column("retention_mode", sa.String(), nullable=False),
        sa.Column("schema_revision", sa.String(), nullable=False),
        sa.Column("schema_fingerprint", sa.String(64), nullable=False),
        sa.Column("adapter_version", sa.String(), nullable=False),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_effective_period", postgresql.DATERANGE(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "source_id <> '' AND official_release_id <> '' AND schema_revision <> '' AND adapter_version <> ''",
            name="ck_change_atlas_source_releases_identity_fields",
        ),
        sa.CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_change_atlas_source_releases_sha256"
        ),
        sa.CheckConstraint("byte_length >= 0", name="ck_change_atlas_source_releases_byte_length"),
        sa.CheckConstraint("media_type <> ''", name="ck_change_atlas_source_releases_media_type"),
        sa.CheckConstraint(
            "artifact_reference <> ''", name="ck_change_atlas_source_releases_artifact_reference"
        ),
        sa.CheckConstraint(
            "retention_mode IN ('redistributable_exact_bytes','operator_restricted_exact_bytes','metadata_only')",
            name="ck_change_atlas_source_releases_retention_mode",
        ),
        sa.CheckConstraint(
            "schema_fingerprint ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_source_releases_schema_fingerprint",
        ),
        *_time_range_checks("source_effective_period", "ca_source_release", nullable=True),
        sa.UniqueConstraint(
            "source_id", "content_sha256", name="uq_change_atlas_source_releases_identity"
        ),
        sa.UniqueConstraint("id", "source_id", name="uq_change_atlas_source_releases_id_source"),
    )
    op.create_index(
        "ix_change_atlas_source_releases_source_published",
        "change_atlas_source_releases",
        ["source_id", "source_published_at"],
    )
    op.create_index(
        "ix_change_atlas_source_releases_official_release",
        "change_atlas_source_releases",
        ["source_id", "official_release_id"],
    )

    op.create_table(
        "change_atlas_fetch_observations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("observation_key", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("source_release_id", sa.BigInteger(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("requested_url", sa.String(), nullable=False),
        sa.Column("final_url", sa.String(), nullable=True),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("response_byte_length", sa.BigInteger(), nullable=True),
        sa.Column("etag", sa.String(), nullable=True),
        sa.Column("last_modified", sa.String(), nullable=True),
        sa.Column("adapter_version", sa.String(), nullable=False),
        sa.Column("error_code", sa.String(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_fetch_observation_release_source",
        ),
        sa.CheckConstraint(
            "observation_key <> '' AND source_id <> '' AND requested_url <> '' AND adapter_version <> ''",
            name="ck_change_atlas_fetch_observations_nonempty",
        ),
        sa.CheckConstraint(
            "outcome IN ('success','not_modified','failure')",
            name="ck_change_atlas_fetch_observations_outcome",
        ),
        sa.CheckConstraint(
            "(outcome = 'success' AND http_status IS NOT NULL AND http_status BETWEEN 200 AND 299 AND source_release_id IS NOT NULL AND final_url IS NOT NULL AND response_byte_length IS NOT NULL AND response_byte_length >= 0 AND error_code IS NULL AND error_message IS NULL) OR (outcome = 'not_modified' AND http_status IS NOT NULL AND http_status = 304 AND source_release_id IS NOT NULL AND final_url IS NOT NULL AND response_byte_length IS NOT NULL AND response_byte_length >= 0 AND error_code IS NULL AND error_message IS NULL) OR (outcome = 'failure' AND source_release_id IS NULL AND error_message IS NOT NULL)",
            name="ck_change_atlas_fetch_observations_coherence",
        ),
        sa.CheckConstraint(
            "http_status IS NULL OR http_status BETWEEN 100 AND 599",
            name="ck_change_atlas_fetch_observations_http_status",
        ),
        sa.UniqueConstraint("observation_key", name="uq_change_atlas_fetch_observations_key"),
        sa.UniqueConstraint(
            "id",
            "source_release_id",
            "source_id",
            name="uq_change_atlas_fetch_observations_lineage",
        ),
    )
    op.create_index(
        "ix_change_atlas_fetch_observations_release",
        "change_atlas_fetch_observations",
        ["source_release_id", "observed_at"],
    )
    op.create_index(
        "ix_change_atlas_fetch_observations_source",
        "change_atlas_fetch_observations",
        ["source_id", "observed_at"],
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_reject_evidence_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Change Atlas evidence rows are immutable after insert'
                USING ERRCODE = '23514';
        END;
        $$
        """
    )
    for trigger_name, table_name in (
        ("change_atlas_source_release_immutable", "change_atlas_source_releases"),
        ("change_atlas_fetch_observation_immutable", "change_atlas_fetch_observations"),
    ):
        op.execute(
            f"""
            CREATE TRIGGER {trigger_name}
            BEFORE UPDATE OR DELETE ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION change_atlas_reject_evidence_mutation()
            """
        )

    op.create_table(
        "change_atlas_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("event_key", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "event_key <> '' AND category <> ''", name="ck_change_atlas_events_nonempty"
        ),
        sa.UniqueConstraint("event_key", name="uq_change_atlas_events_event_key"),
    )

    op.create_table(
        "change_atlas_event_versions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "event_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_events.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("owner_code", sa.String(), nullable=False),
        sa.Column("owner_name", sa.String(), nullable=False),
        sa.Column("limitations", postgresql.JSONB(), nullable=False),
        sa.Column("lifecycle_state", sa.String(), nullable=False),
        sa.Column("raw_lifecycle_state", sa.String(), nullable=False),
        sa.Column("commitment", sa.String(), nullable=False),
        sa.Column("commitment_confidence", sa.Float(), nullable=False),
        sa.Column("source_confidence", sa.Float(), nullable=False),
        sa.Column("date_confidence", sa.Float(), nullable=False),
        sa.Column("geometry_family", sa.String(), nullable=False),
        sa.Column("timing_state", sa.String(), nullable=False),
        sa.Column("date_precision", sa.String(), nullable=False),
        sa.Column("delivery_period", postgresql.DATERANGE(), nullable=True),
        sa.Column("effective_period", postgresql.DATERANGE(), nullable=False),
        sa.Column("knowledge_period", postgresql.TSTZRANGE(), nullable=False),
        sa.Column("public_activation_period", postgresql.TSTZRANGE(), nullable=True),
        sa.Column("source_published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_state", sa.String(), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_version_id", sa.BigInteger(), nullable=True),
        sa.Column("capacity", sa.Float(), nullable=True),
        sa.Column("capacity_unit", sa.String(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "version_number > 0 AND title <> '' AND owner_code <> '' AND owner_name <> '' AND raw_lifecycle_state <> '' AND commitment <> ''",
            name="ck_change_atlas_event_versions_nonempty",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(limitations) = 'object'",
            name="ck_change_atlas_event_versions_limitations",
        ),
        sa.CheckConstraint(
            f"lifecycle_state IN ({LIFECYCLE})", name="ck_change_atlas_event_versions_lifecycle"
        ),
        sa.CheckConstraint(
            f"date_precision IN ({PRECISION})", name="ck_change_atlas_event_versions_precision"
        ),
        sa.CheckConstraint(
            f"timing_state IN ({TIMING})", name="ck_change_atlas_event_versions_timing"
        ),
        sa.CheckConstraint(
            f"geometry_family IN ({FAMILY})", name="ck_change_atlas_event_versions_geometry_family"
        ),
        sa.CheckConstraint(
            f"review_state IN ({REVIEW})", name="ck_change_atlas_event_versions_review"
        ),
        sa.CheckConstraint(
            "commitment_confidence BETWEEN 0 AND 1 AND source_confidence BETWEEN 0 AND 1 AND date_confidence BETWEEN 0 AND 1",
            name="ck_change_atlas_event_versions_confidence",
        ),
        sa.CheckConstraint(
            "(timing_state = 'bounded' AND delivery_period IS NOT NULL AND NOT lower_inf(delivery_period) AND NOT upper_inf(delivery_period) AND date_precision <> 'unknown') OR (timing_state IN ('unscheduled','unknown') AND delivery_period IS NULL AND date_precision = 'unknown')",
            name="ck_change_atlas_event_versions_timing_coherence",
        ),
        sa.CheckConstraint(
            "(review_state = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND accepted_at IS NOT NULL) OR (review_state = 'not_required' AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NOT NULL) OR (review_state IN ('proposed','validation_failed','needs_review') AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NULL)",
            name="ck_change_atlas_event_versions_review_coherence",
        ),
        sa.CheckConstraint(
            "accepted_at IS NULL OR source_published_at IS NULL OR accepted_at >= source_published_at",
            name="ck_change_atlas_event_versions_acceptance_after_source",
        ),
        sa.CheckConstraint(
            "reviewed_at IS NULL OR accepted_at IS NULL OR accepted_at >= reviewed_at",
            name="ck_change_atlas_event_versions_acceptance_after_review",
        ),
        sa.CheckConstraint(
            "review_state NOT IN ('approved','not_required') OR lower(knowledge_period) >= accepted_at",
            name="ck_change_atlas_event_versions_knowledge_after_acceptance",
        ),
        sa.CheckConstraint(
            "public_activation_period IS NULL OR (accepted_at IS NOT NULL AND lower(public_activation_period) >= accepted_at AND lower(public_activation_period) >= lower(knowledge_period))",
            name="ck_change_atlas_event_versions_public_chronology",
        ),
        sa.CheckConstraint(
            "(capacity IS NULL AND capacity_unit IS NULL) OR (capacity IS NOT NULL AND capacity >= 0 AND capacity_unit IS NOT NULL AND capacity_unit <> '')",
            name="ck_change_atlas_event_versions_capacity",
        ),
        sa.CheckConstraint(
            "supersedes_version_id IS NULL OR supersedes_version_id <> id",
            name="ck_change_atlas_event_versions_supersedes_nonself",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_version_id", "event_id"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.event_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_event_versions_supersedes_same_event",
        ),
        *_time_range_checks("delivery_period", "ca_event_version", nullable=True),
        *_time_range_checks("effective_period", "ca_event_version"),
        *_time_range_checks("knowledge_period", "ca_event_version"),
        *_time_range_checks("public_activation_period", "ca_event_version", nullable=True),
        sa.UniqueConstraint(
            "event_id", "version_number", name="uq_change_atlas_event_versions_event_version"
        ),
        sa.UniqueConstraint("id", "event_id", name="uq_change_atlas_event_versions_id_event"),
        sa.UniqueConstraint(
            "id", "geometry_family", name="uq_change_atlas_event_versions_id_family"
        ),
    )
    op.create_index(
        "ix_change_atlas_event_versions_knowledge_gist",
        "change_atlas_event_versions",
        ["knowledge_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_event_versions_effective_gist",
        "change_atlas_event_versions",
        ["effective_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_event_versions_public_gist",
        "change_atlas_event_versions",
        ["public_activation_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_event_versions_asof",
        "change_atlas_event_versions",
        ["event_id", "review_state", "accepted_at", "source_published_at"],
    )
    op.create_exclude_constraint(
        "ex_change_atlas_event_versions_canonical_knowledge",
        "change_atlas_event_versions",
        ("event_id", "="),
        ("knowledge_period", "&&"),
        using="gist",
        where=sa.text("review_state IN ('approved','not_required') AND accepted_at IS NOT NULL"),
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_reject_event_version_identity_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            knowledge_change_allowed boolean;
            public_change_allowed boolean;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.review_state IN ('approved', 'not_required')
                   AND OLD.accepted_at IS NOT NULL THEN
                    RAISE EXCEPTION 'Change Atlas accepted history is immutable'
                        USING ERRCODE = '23514';
                END IF;
                RETURN OLD;
            END IF;

            IF NEW.id IS DISTINCT FROM OLD.id
               OR NEW.event_id IS DISTINCT FROM OLD.event_id
               OR NEW.version_number IS DISTINCT FROM OLD.version_number
               OR NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id THEN
                RAISE EXCEPTION 'Change Atlas event-version identity is immutable after insert'
                    USING ERRCODE = '23514';
            END IF;

            IF OLD.accepted_at IS NULL
               AND NEW.accepted_at IS NOT NULL
               AND NEW.review_state NOT IN ('approved', 'not_required') THEN
                RAISE EXCEPTION 'Change Atlas acceptance is immutable without a coherent review transition'
                    USING ERRCODE = '23514';
            END IF;

            IF OLD.review_state IN ('approved', 'not_required')
               AND OLD.accepted_at IS NOT NULL THEN
                IF ROW(
                    NEW.title, NEW.description, NEW.owner_code, NEW.owner_name,
                    NEW.limitations, NEW.lifecycle_state, NEW.raw_lifecycle_state,
                    NEW.commitment, NEW.commitment_confidence, NEW.source_confidence,
                    NEW.date_confidence, NEW.geometry_family, NEW.timing_state,
                    NEW.date_precision, NEW.delivery_period, NEW.effective_period,
                    NEW.source_published_at, NEW.review_state, NEW.reviewed_by,
                    NEW.reviewed_at, NEW.accepted_at, NEW.capacity, NEW.capacity_unit,
                    NEW.created_at
                ) IS DISTINCT FROM ROW(
                    OLD.title, OLD.description, OLD.owner_code, OLD.owner_name,
                    OLD.limitations, OLD.lifecycle_state, OLD.raw_lifecycle_state,
                    OLD.commitment, OLD.commitment_confidence, OLD.source_confidence,
                    OLD.date_confidence, OLD.geometry_family, OLD.timing_state,
                    OLD.date_precision, OLD.delivery_period, OLD.effective_period,
                    OLD.source_published_at, OLD.review_state, OLD.reviewed_by,
                    OLD.reviewed_at, OLD.accepted_at, OLD.capacity, OLD.capacity_unit,
                    OLD.created_at
                ) THEN
                    RAISE EXCEPTION 'Change Atlas accepted history is immutable'
                        USING ERRCODE = '23514';
                END IF;

                knowledge_change_allowed :=
                    NEW.knowledge_period IS NOT DISTINCT FROM OLD.knowledge_period
                    OR (
                        lower(NEW.knowledge_period) = lower(OLD.knowledge_period)
                        AND upper_inf(OLD.knowledge_period)
                        AND NOT upper_inf(NEW.knowledge_period)
                    );
                public_change_allowed :=
                    NEW.public_activation_period IS NOT DISTINCT FROM OLD.public_activation_period
                    OR (
                        OLD.public_activation_period IS NULL
                        AND NEW.public_activation_period IS NOT NULL
                        AND upper_inf(NEW.public_activation_period)
                    )
                    OR (
                        OLD.public_activation_period IS NOT NULL
                        AND NEW.public_activation_period IS NOT NULL
                        AND lower(NEW.public_activation_period) = lower(OLD.public_activation_period)
                        AND upper_inf(OLD.public_activation_period)
                        AND NOT upper_inf(NEW.public_activation_period)
                    );
                IF NOT knowledge_change_allowed THEN
                    RAISE EXCEPTION 'Change Atlas accepted history is immutable: knowledge may only be closed once'
                        USING ERRCODE = '23514';
                END IF;
                IF NOT public_change_allowed THEN
                    RAISE EXCEPTION 'Change Atlas accepted history is immutable: public activation may only be set or closed once'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER change_atlas_event_version_identity_immutable
        BEFORE UPDATE OR DELETE ON change_atlas_event_versions
        FOR EACH ROW EXECUTE FUNCTION change_atlas_reject_event_version_identity_mutation()
        """
    )

    op.create_table(
        "change_atlas_event_version_sources",
        sa.Column(
            "event_version_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_event_versions.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "source_release_id",
            sa.BigInteger(),
            primary_key=True,
        ),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("fetch_observation_id", sa.BigInteger(), primary_key=True),
        sa.Column("evidence_locator", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_ca_event_version_source_release",
        ),
        sa.ForeignKeyConstraint(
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
        sa.CheckConstraint(
            "source_id <> '' AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_ca_event_version_sources_evidence",
        ),
        sa.UniqueConstraint(
            "event_version_id",
            "source_release_id",
            "source_id",
            "fetch_observation_id",
            name="uq_ca_event_version_sources_lineage",
        ),
    )
    op.create_index(
        "ix_change_atlas_event_version_sources_release",
        "change_atlas_event_version_sources",
        ["source_release_id", "event_version_id"],
    )
    op.create_index(
        "ix_change_atlas_event_version_sources_observation",
        "change_atlas_event_version_sources",
        ["fetch_observation_id", "event_version_id"],
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_reject_accepted_source_link_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            parent_ids bigint[];
        BEGIN
            IF TG_OP = 'INSERT' THEN
                parent_ids := ARRAY[NEW.event_version_id];
            ELSIF TG_OP = 'DELETE' THEN
                parent_ids := ARRAY[OLD.event_version_id];
            ELSE
                parent_ids := ARRAY[OLD.event_version_id, NEW.event_version_id];
            END IF;

            PERFORM version.id
            FROM change_atlas_event_versions AS version
            WHERE version.id = ANY(parent_ids)
            ORDER BY version.id
            FOR UPDATE;

            IF EXISTS (
                SELECT 1
                FROM change_atlas_event_versions AS version
                WHERE version.id = ANY(parent_ids)
                  AND version.review_state IN ('approved', 'not_required')
                  AND version.accepted_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Change Atlas accepted source lineage is immutable'
                    USING ERRCODE = '23514';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER change_atlas_source_link_accepted_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON change_atlas_event_version_sources
        FOR EACH ROW EXECUTE FUNCTION change_atlas_reject_accepted_source_link_mutation()
        """
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_lock_event_versions(candidate_ids bigint[]) RETURNS void
        LANGUAGE plpgsql AS $$
        DECLARE
            candidate_id bigint;
        BEGIN
            FOR candidate_id IN
                SELECT DISTINCT value
                FROM unnest(candidate_ids) AS value
                WHERE value IS NOT NULL
                ORDER BY value
            LOOP
                PERFORM pg_advisory_xact_lock(1128350036, hashint8(candidate_id));
            END LOOP;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_enforce_canonical_lineage() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            version_id bigint;
            new_version_id bigint;
            old_version_id bigint;
            affected_ids bigint[];
        BEGIN
            IF TG_TABLE_NAME = 'change_atlas_event_versions' THEN
                IF TG_OP <> 'DELETE' THEN new_version_id := NEW.id; END IF;
                IF TG_OP <> 'INSERT' THEN old_version_id := OLD.id; END IF;
            ELSE
                IF TG_OP <> 'DELETE' THEN new_version_id := NEW.event_version_id; END IF;
                IF TG_OP <> 'INSERT' THEN old_version_id := OLD.event_version_id; END IF;
            END IF;

            affected_ids := ARRAY[new_version_id, old_version_id];

            PERFORM change_atlas_lock_event_versions(affected_ids);

            FOR version_id IN
                SELECT DISTINCT candidate_id
                FROM unnest(affected_ids) AS candidate_id
                WHERE candidate_id IS NOT NULL
                ORDER BY candidate_id
            LOOP
                IF EXISTS (
                    SELECT 1
                    FROM change_atlas_event_versions current_version
                    JOIN change_atlas_event_versions prior_version
                      ON prior_version.id = current_version.supersedes_version_id
                    WHERE current_version.id = version_id
                      AND prior_version.version_number >= current_version.version_number
                ) THEN
                    RAISE EXCEPTION 'Change Atlas event version % must supersede a lower version number', version_id
                        USING ERRCODE = '23514';
                ELSIF EXISTS (
                    SELECT 1 FROM change_atlas_event_versions v
                    WHERE v.id = version_id
                      AND v.review_state IN ('approved', 'not_required')
                      AND v.accepted_at IS NOT NULL
                ) AND NOT EXISTS (
                    SELECT 1
                    FROM change_atlas_event_version_sources s
                    JOIN change_atlas_fetch_observations o
                      ON o.id = s.fetch_observation_id
                     AND o.source_release_id = s.source_release_id
                     AND o.source_id = s.source_id
                    WHERE s.event_version_id = version_id
                      AND o.outcome IN ('success', 'not_modified')
                ) THEN
                    RAISE EXCEPTION 'accepted Change Atlas event version % lacks valid observation-backed source lineage', version_id
                        USING ERRCODE = '23514';
                ELSIF EXISTS (
                    SELECT 1
                    FROM change_atlas_event_versions v
                    JOIN change_atlas_event_version_sources s ON s.event_version_id = v.id
                    JOIN change_atlas_fetch_observations o
                      ON o.id = s.fetch_observation_id
                     AND o.source_release_id = s.source_release_id
                     AND o.source_id = s.source_id
                    WHERE v.id = version_id
                      AND v.review_state IN ('approved', 'not_required')
                      AND v.accepted_at IS NOT NULL
                      AND (o.observed_at > v.accepted_at OR o.observed_at > lower(v.knowledge_period))
                ) THEN
                    RAISE EXCEPTION 'Change Atlas event version % has a fetch observation that postdates acceptance or knowledge', version_id
                        USING ERRCODE = '23514';
                END IF;
            END LOOP;
            RETURN NULL;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER change_atlas_event_version_lineage_required
        AFTER INSERT OR UPDATE OR DELETE ON change_atlas_event_versions
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION change_atlas_enforce_canonical_lineage()
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER change_atlas_source_link_lineage_required
        AFTER INSERT OR UPDATE OR DELETE ON change_atlas_event_version_sources
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
        EXECUTE FUNCTION change_atlas_enforce_canonical_lineage()
        """
    )

    op.create_table(
        "change_atlas_milestones",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "event_version_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_event_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("milestone_type", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("timing_state", sa.String(), nullable=False),
        sa.Column("date_precision", sa.String(), nullable=False),
        sa.Column("delivery_period", postgresql.DATERANGE(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "milestone_type <> '' AND label <> '' AND sequence >= 0",
            name="ck_change_atlas_milestones_nonempty",
        ),
        sa.CheckConstraint(
            f"timing_state IN ({TIMING}) AND date_precision IN ({PRECISION})",
            name="ck_change_atlas_milestones_taxonomy",
        ),
        sa.CheckConstraint(
            "(timing_state = 'bounded' AND delivery_period IS NOT NULL AND NOT lower_inf(delivery_period) AND NOT upper_inf(delivery_period) AND date_precision <> 'unknown') OR (timing_state IN ('unscheduled','unknown') AND delivery_period IS NULL AND date_precision = 'unknown')",
            name="ck_change_atlas_milestones_timing_coherence",
        ),
        *_time_range_checks("delivery_period", "ca_milestone", nullable=True),
        sa.UniqueConstraint(
            "event_version_id", "sequence", name="uq_change_atlas_milestones_sequence"
        ),
    )

    op.create_table(
        "change_atlas_event_relationships",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("event_version_id", sa.BigInteger(), nullable=False),
        sa.Column("source_event_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "target_event_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_events.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("relationship_type", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(
            ["event_version_id", "source_event_id"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.event_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_relationships_version_source",
        ),
        sa.CheckConstraint(
            "source_event_id <> target_event_id", name="ck_change_atlas_event_relationships_nonself"
        ),
        sa.CheckConstraint(
            "relationship_type <> ''", name="ck_change_atlas_event_relationships_type"
        ),
        sa.UniqueConstraint(
            "event_version_id",
            "target_event_id",
            "relationship_type",
            name="uq_change_atlas_event_relationships_identity",
        ),
    )

    op.create_table(
        "change_atlas_geometry_versions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("event_version_id", sa.BigInteger(), nullable=False),
        sa.Column("source_release_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("fetch_observation_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence_locator", postgresql.JSONB(), nullable=False),
        sa.Column("plan_version", sa.String(), nullable=False),
        sa.Column("source_crs_epsg", sa.Integer(), nullable=False),
        sa.Column("geometry_family", sa.String(), nullable=False),
        sa.Column("geometry_role", sa.String(), nullable=False),
        sa.Column("geometry_method", sa.String(), nullable=False),
        sa.Column("geometry_precision", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("review_state", sa.String(), nullable=False),
        sa.Column("reviewed_by", sa.String(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("effective_period", postgresql.DATERANGE(), nullable=False),
        sa.Column("knowledge_period", postgresql.TSTZRANGE(), nullable=False),
        sa.Column(
            "geometry",
            geoalchemy2.Geometry(geometry_type="GEOMETRY", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["event_version_id", "geometry_family"],
            ["change_atlas_event_versions.id", "change_atlas_event_versions.geometry_family"],
            ondelete="RESTRICT",
            name="fk_change_atlas_geometry_versions_event_family",
        ),
        sa.ForeignKeyConstraint(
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
        sa.CheckConstraint(
            "source_id <> '' AND plan_version <> '' AND source_crs_epsg > 0 AND geometry_role <> '' AND geometry_precision <> '' AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_change_atlas_geometry_versions_nonempty",
        ),
        sa.CheckConstraint(
            "geometry_family IN ('point','line','polygon')",
            name="ck_change_atlas_geometry_versions_family",
        ),
        sa.CheckConstraint(
            f"geometry_method IN ({METHOD})", name="ck_change_atlas_geometry_versions_method"
        ),
        sa.CheckConstraint(
            f"review_state IN ({REVIEW})", name="ck_change_atlas_geometry_versions_review"
        ),
        sa.CheckConstraint(
            "confidence BETWEEN 0 AND 1", name="ck_change_atlas_geometry_versions_confidence"
        ),
        sa.CheckConstraint(
            "(review_state = 'approved' AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND accepted_at IS NOT NULL) OR (review_state = 'not_required' AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NOT NULL) OR (review_state IN ('proposed','validation_failed','needs_review') AND reviewed_by IS NULL AND reviewed_at IS NULL AND accepted_at IS NULL)",
            name="ck_change_atlas_geometry_versions_review_coherence",
        ),
        sa.CheckConstraint(
            "reviewed_at IS NULL OR accepted_at IS NULL OR accepted_at >= reviewed_at",
            name="ck_change_atlas_geometry_versions_chronology",
        ),
        sa.CheckConstraint(
            "review_state NOT IN ('approved','not_required') OR lower(knowledge_period) >= accepted_at",
            name="ck_change_atlas_geometry_versions_knowledge_after_acceptance",
        ),
        sa.CheckConstraint(
            "(geometry_family = 'point' AND GeometryType(geometry) IN ('POINT','MULTIPOINT')) OR (geometry_family = 'line' AND GeometryType(geometry) IN ('LINESTRING','MULTILINESTRING')) OR (geometry_family = 'polygon' AND GeometryType(geometry) IN ('POLYGON','MULTIPOLYGON'))",
            name="ck_change_atlas_geometry_versions_type",
        ),
        sa.CheckConstraint(
            "NOT ST_IsEmpty(geometry) AND ST_CoordDim(geometry) = 2 AND ST_SRID(geometry) = 4326 AND ST_IsValid(geometry) AND ST_XMin(Box3D(geometry)) >= -180 AND ST_XMax(Box3D(geometry)) <= 180 AND ST_YMin(Box3D(geometry)) >= -90 AND ST_YMax(Box3D(geometry)) <= 90",
            name="ck_change_atlas_geometry_versions_valid_wgs84",
        ),
        *_time_range_checks("effective_period", "ca_geometry_version"),
        *_time_range_checks("knowledge_period", "ca_geometry_version"),
    )
    op.create_exclude_constraint(
        "ex_change_atlas_geometry_versions_canonical_role_knowledge",
        "change_atlas_geometry_versions",
        ("event_version_id", "="),
        ("geometry_role", "="),
        ("knowledge_period", "&&"),
        using="gist",
        where=sa.text("review_state IN ('approved','not_required') AND accepted_at IS NOT NULL"),
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_geometry_gist",
        "change_atlas_geometry_versions",
        ["geometry"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_knowledge_gist",
        "change_atlas_geometry_versions",
        ["knowledge_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_effective_gist",
        "change_atlas_geometry_versions",
        ["effective_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_asof",
        "change_atlas_geometry_versions",
        ["event_version_id", "review_state", "accepted_at"],
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_observation",
        "change_atlas_geometry_versions",
        ["fetch_observation_id", "event_version_id"],
    )

    op.create_table(
        "change_atlas_planning_parcel_versions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("source_release_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("fetch_observation_id", sa.BigInteger(), nullable=False),
        sa.Column("parcel_key", sa.String(), nullable=False),
        sa.Column("plan_version", sa.String(), nullable=False),
        sa.Column("land_use", sa.String(), nullable=False),
        sa.Column("source_crs_epsg", sa.Integer(), nullable=False),
        sa.Column("geometry_method", sa.String(), nullable=False),
        sa.Column("geometry_precision", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("evidence_locator", postgresql.JSONB(), nullable=False),
        sa.Column("effective_period", postgresql.DATERANGE(), nullable=False),
        sa.Column("knowledge_period", postgresql.TSTZRANGE(), nullable=False),
        sa.Column("public_activation_period", postgresql.TSTZRANGE(), nullable=True),
        sa.Column(
            "geometry",
            geoalchemy2.Geometry(geometry_type="GEOMETRY", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_release_id", "source_id"],
            ["change_atlas_source_releases.id", "change_atlas_source_releases.source_id"],
            ondelete="RESTRICT",
            name="fk_ca_planning_parcel_release",
        ),
        sa.ForeignKeyConstraint(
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
        sa.CheckConstraint(
            "source_id <> '' AND parcel_key <> '' AND plan_version <> '' AND land_use <> '' AND source_crs_epsg > 0 AND geometry_precision <> '' AND confidence BETWEEN 0 AND 1 AND jsonb_typeof(evidence_locator) = 'object' AND evidence_locator <> '{}'::jsonb",
            name="ck_change_atlas_planning_parcel_nonempty",
        ),
        sa.CheckConstraint(
            f"geometry_method IN ({METHOD})",
            name="ck_change_atlas_planning_parcel_method",
        ),
        sa.CheckConstraint(
            "GeometryType(geometry) IN ('POLYGON','MULTIPOLYGON')",
            name="ck_change_atlas_planning_parcel_polygon",
        ),
        sa.CheckConstraint(
            "NOT ST_IsEmpty(geometry) AND ST_CoordDim(geometry) = 2 AND ST_SRID(geometry) = 4326 AND ST_IsValid(geometry) AND ST_XMin(Box3D(geometry)) >= -180 AND ST_XMax(Box3D(geometry)) <= 180 AND ST_YMin(Box3D(geometry)) >= -90 AND ST_YMax(Box3D(geometry)) <= 90",
            name="ck_change_atlas_planning_parcel_valid_wgs84",
        ),
        *_time_range_checks(
            "effective_period",
            "ca_planning_parcel",
        ),
        *_time_range_checks("knowledge_period", "ca_planning_parcel"),
        *_time_range_checks("public_activation_period", "ca_planning_parcel", nullable=True),
        sa.CheckConstraint(
            "public_activation_period IS NULL OR lower(public_activation_period) >= lower(knowledge_period)",
            name="ck_change_atlas_planning_parcel_public_chronology",
        ),
        sa.UniqueConstraint(
            "source_release_id",
            "parcel_key",
            "plan_version",
            name="uq_change_atlas_planning_parcel_identity",
        ),
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_geometry_gist",
        "change_atlas_planning_parcel_versions",
        ["geometry"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_knowledge_gist",
        "change_atlas_planning_parcel_versions",
        ["knowledge_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_effective_gist",
        "change_atlas_planning_parcel_versions",
        ["effective_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_public_gist",
        "change_atlas_planning_parcel_versions",
        ["public_activation_period"],
        postgresql_using="gist",
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_asof",
        "change_atlas_planning_parcel_versions",
        ["parcel_key", "plan_version", "source_release_id"],
    )
    op.create_index(
        "ix_change_atlas_planning_parcel_observation",
        "change_atlas_planning_parcel_versions",
        ["fetch_observation_id", "source_release_id"],
    )

    op.execute(
        """
        CREATE FUNCTION change_atlas_enforce_spatial_chronology() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            geometry_ids bigint[] := ARRAY[]::bigint[];
            parcel_ids bigint[] := ARRAY[]::bigint[];
            observation_ids bigint[] := ARRAY[]::bigint[];
            parent_ids bigint[] := ARRAY[]::bigint[];
        BEGIN
            IF TG_TABLE_NAME = 'change_atlas_geometry_versions' THEN
                IF TG_OP <> 'DELETE' THEN
                    geometry_ids := array_append(geometry_ids, NEW.id);
                    parent_ids := array_append(parent_ids, NEW.event_version_id);
                END IF;
                IF TG_OP <> 'INSERT' THEN
                    geometry_ids := array_append(geometry_ids, OLD.id);
                    parent_ids := array_append(parent_ids, OLD.event_version_id);
                END IF;
            ELSIF TG_TABLE_NAME = 'change_atlas_planning_parcel_versions' THEN
                IF TG_OP <> 'DELETE' THEN
                    parcel_ids := array_append(parcel_ids, NEW.id);
                END IF;
                IF TG_OP <> 'INSERT' THEN
                    parcel_ids := array_append(parcel_ids, OLD.id);
                END IF;
            ELSIF TG_TABLE_NAME = 'change_atlas_fetch_observations' THEN
                IF TG_OP <> 'DELETE' THEN
                    observation_ids := array_append(observation_ids, NEW.id);
                END IF;
                IF TG_OP <> 'INSERT' THEN
                    observation_ids := array_append(observation_ids, OLD.id);
                END IF;
            ELSIF TG_TABLE_NAME = 'change_atlas_event_versions' THEN
                IF TG_OP <> 'DELETE' THEN
                    parent_ids := array_append(parent_ids, NEW.id);
                END IF;
                IF TG_OP <> 'INSERT' THEN
                    parent_ids := array_append(parent_ids, OLD.id);
                END IF;
            ELSIF TG_TABLE_NAME = 'change_atlas_event_version_sources' THEN
                IF TG_OP <> 'DELETE' THEN
                    parent_ids := array_append(parent_ids, NEW.event_version_id);
                END IF;
                IF TG_OP <> 'INSERT' THEN
                    parent_ids := array_append(parent_ids, OLD.event_version_id);
                END IF;
            END IF;

            PERFORM change_atlas_lock_event_versions(parent_ids);

            IF EXISTS (
                SELECT 1
                FROM change_atlas_geometry_versions AS geometry_version
                JOIN change_atlas_fetch_observations AS observation
                  ON observation.id = geometry_version.fetch_observation_id
                 AND observation.source_release_id = geometry_version.source_release_id
                 AND observation.source_id = geometry_version.source_id
                WHERE (
                    (
                        geometry_version.review_state = 'approved'
                        AND observation.observed_at > geometry_version.reviewed_at
                    )
                    OR (
                        geometry_version.review_state = 'not_required'
                        AND observation.observed_at > geometry_version.accepted_at
                    )
                )
                  AND (
                    geometry_version.id = ANY(geometry_ids)
                    OR observation.id = ANY(observation_ids)
                    OR geometry_version.event_version_id = ANY(parent_ids)
                  )
            ) THEN
                RAISE EXCEPTION
                    'Change Atlas geometry observation postdates review or acceptance'
                    USING ERRCODE = '23514';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM change_atlas_geometry_versions AS geometry_version
                JOIN change_atlas_fetch_observations AS observation
                  ON observation.id = geometry_version.fetch_observation_id
                 AND observation.source_release_id = geometry_version.source_release_id
                 AND observation.source_id = geometry_version.source_id
                WHERE observation.observed_at > lower(geometry_version.knowledge_period)
                  AND (
                    geometry_version.id = ANY(geometry_ids)
                    OR observation.id = ANY(observation_ids)
                    OR geometry_version.event_version_id = ANY(parent_ids)
                  )
            ) THEN
                RAISE EXCEPTION
                    'Change Atlas geometry observation postdates knowledge'
                    USING ERRCODE = '23514';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM change_atlas_geometry_versions AS geometry_version
                JOIN change_atlas_event_versions AS event_version
                  ON event_version.id = geometry_version.event_version_id
                WHERE lower(geometry_version.knowledge_period)
                    < lower(event_version.knowledge_period)
                  AND (
                    geometry_version.id = ANY(geometry_ids)
                    OR geometry_version.fetch_observation_id = ANY(observation_ids)
                    OR event_version.id = ANY(parent_ids)
                  )
            ) THEN
                RAISE EXCEPTION
                    'Change Atlas geometry knowledge predates parent event-version knowledge'
                    USING ERRCODE = '23514';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM change_atlas_planning_parcel_versions AS parcel_version
                JOIN change_atlas_fetch_observations AS observation
                  ON observation.id = parcel_version.fetch_observation_id
                 AND observation.source_release_id = parcel_version.source_release_id
                 AND observation.source_id = parcel_version.source_id
                WHERE observation.observed_at > lower(parcel_version.knowledge_period)
                  AND (
                    parcel_version.id = ANY(parcel_ids)
                    OR observation.id = ANY(observation_ids)
                  )
            ) THEN
                RAISE EXCEPTION
                    'Change Atlas planning parcel observation postdates knowledge'
                    USING ERRCODE = '23514';
            END IF;

            RETURN NULL;
        END;
        $$
        """
    )
    for trigger_name, table_name in (
        ("change_atlas_geometry_spatial_chronology", "change_atlas_geometry_versions"),
        ("change_atlas_parcel_spatial_chronology", "change_atlas_planning_parcel_versions"),
        ("change_atlas_observation_spatial_chronology", "change_atlas_fetch_observations"),
        ("change_atlas_parent_spatial_chronology", "change_atlas_event_versions"),
        ("change_atlas_source_link_spatial_chronology", "change_atlas_event_version_sources"),
    ):
        op.execute(
            f"""
            CREATE CONSTRAINT TRIGGER {trigger_name}
            AFTER INSERT OR UPDATE OR DELETE ON {table_name}
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
            EXECUTE FUNCTION change_atlas_enforce_spatial_chronology()
            """
        )

    op.execute(
        """
        CREATE FUNCTION change_atlas_reject_accepted_geometry_insert() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM version.id
            FROM change_atlas_event_versions AS version
            WHERE version.id = NEW.event_version_id
            FOR UPDATE;

            IF EXISTS (
                SELECT 1
                FROM change_atlas_event_versions AS version
                WHERE version.id = NEW.event_version_id
                  AND version.review_state IN ('approved', 'not_required')
                  AND version.accepted_at IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'Change Atlas accepted geometry lineage is immutable'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER change_atlas_geometry_parent_accepted_immutable
        BEFORE INSERT ON change_atlas_geometry_versions
        FOR EACH ROW EXECUTE FUNCTION change_atlas_reject_accepted_geometry_insert()
        """
    )

    op.execute(
        """
        CREATE FUNCTION change_atlas_guard_canonical_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            parent_ids bigint[];
            parent_is_canonical boolean := false;
        BEGIN
            IF TG_TABLE_NAME = 'change_atlas_event_versions' THEN
                IF OLD.review_state IN ('approved', 'not_required') AND OLD.accepted_at IS NOT NULL THEN
                    IF TG_OP = 'DELETE' THEN
                        RAISE EXCEPTION 'accepted Change Atlas event versions are immutable'
                            USING ERRCODE = '23514';
                    END IF;
                    IF (to_jsonb(NEW) - ARRAY['knowledge_period', 'public_activation_period'])
                        IS DISTINCT FROM
                       (to_jsonb(OLD) - ARRAY['knowledge_period', 'public_activation_period']) THEN
                        RAISE EXCEPTION 'accepted Change Atlas event facts are immutable'
                            USING ERRCODE = '23514';
                    END IF;
                    IF NEW.knowledge_period IS DISTINCT FROM OLD.knowledge_period AND NOT (
                        lower(NEW.knowledge_period) = lower(OLD.knowledge_period)
                        AND upper_inf(OLD.knowledge_period)
                        AND NOT upper_inf(NEW.knowledge_period)
                    ) THEN
                        RAISE EXCEPTION 'accepted Change Atlas knowledge may only be closed once'
                            USING ERRCODE = '23514';
                    END IF;
                    IF NEW.public_activation_period IS DISTINCT FROM OLD.public_activation_period AND NOT (
                        (OLD.public_activation_period IS NULL AND NEW.public_activation_period IS NOT NULL)
                        OR (
                            OLD.public_activation_period IS NOT NULL
                            AND NEW.public_activation_period IS NOT NULL
                            AND lower(NEW.public_activation_period) = lower(OLD.public_activation_period)
                            AND upper_inf(OLD.public_activation_period)
                            AND NOT upper_inf(NEW.public_activation_period)
                        )
                    ) THEN
                        RAISE EXCEPTION 'Change Atlas public activation may only be set or closed once'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
            ELSIF TG_TABLE_NAME = 'change_atlas_geometry_versions' THEN
                IF OLD.review_state IN ('approved', 'not_required') AND OLD.accepted_at IS NOT NULL THEN
                    IF TG_OP = 'DELETE' THEN
                        RAISE EXCEPTION 'accepted Change Atlas geometry is immutable'
                            USING ERRCODE = '23514';
                    END IF;
                    IF (to_jsonb(NEW) - 'knowledge_period') IS DISTINCT FROM
                       (to_jsonb(OLD) - 'knowledge_period') THEN
                        RAISE EXCEPTION 'accepted Change Atlas geometry facts are immutable'
                            USING ERRCODE = '23514';
                    END IF;
                    IF NEW.knowledge_period IS DISTINCT FROM OLD.knowledge_period AND NOT (
                        lower(NEW.knowledge_period) = lower(OLD.knowledge_period)
                        AND upper_inf(OLD.knowledge_period)
                        AND NOT upper_inf(NEW.knowledge_period)
                    ) THEN
                        RAISE EXCEPTION 'accepted Change Atlas geometry knowledge may only be closed once'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
            ELSE
                IF TG_OP = 'INSERT' THEN
                    parent_ids := ARRAY[NEW.event_version_id];
                ELSIF TG_OP = 'DELETE' THEN
                    parent_ids := ARRAY[OLD.event_version_id];
                ELSE
                    parent_ids := ARRAY[OLD.event_version_id, NEW.event_version_id];
                END IF;

                PERFORM version.id
                FROM change_atlas_event_versions AS version
                WHERE version.id = ANY(parent_ids)
                ORDER BY version.id
                FOR UPDATE;

                SELECT EXISTS (
                    SELECT 1
                    FROM change_atlas_event_versions AS version
                    WHERE version.id = ANY(parent_ids)
                      AND version.review_state IN ('approved', 'not_required')
                      AND version.accepted_at IS NOT NULL
                ) INTO parent_is_canonical;
                IF parent_is_canonical THEN
                    RAISE EXCEPTION 'accepted Change Atlas version children are immutable'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    for trigger_name, table_name in (
        ("change_atlas_event_version_z_canonical_immutable", "change_atlas_event_versions"),
        ("change_atlas_source_link_canonical_immutable", "change_atlas_event_version_sources"),
        ("change_atlas_milestone_canonical_immutable", "change_atlas_milestones"),
        ("change_atlas_relationship_canonical_immutable", "change_atlas_event_relationships"),
        ("change_atlas_geometry_canonical_immutable", "change_atlas_geometry_versions"),
    ):
        trigger_events = (
            "INSERT OR UPDATE OR DELETE"
            if table_name
            in (
                "change_atlas_milestones",
                "change_atlas_event_relationships",
            )
            else "UPDATE OR DELETE"
        )
        op.execute(
            f"""
            CREATE TRIGGER {trigger_name}
            BEFORE {trigger_events} ON {table_name}
            FOR EACH ROW EXECUTE FUNCTION change_atlas_guard_canonical_mutation()
            """
        )


def downgrade() -> None:
    for table in (
        "change_atlas_planning_parcel_versions",
        "change_atlas_geometry_versions",
        "change_atlas_event_relationships",
        "change_atlas_milestones",
        "change_atlas_event_version_sources",
        "change_atlas_event_versions",
        "change_atlas_events",
        "change_atlas_fetch_observations",
        "change_atlas_source_releases",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION change_atlas_enforce_spatial_chronology()")
    op.execute("DROP FUNCTION change_atlas_guard_canonical_mutation()")
    op.execute("DROP FUNCTION change_atlas_enforce_canonical_lineage()")
    op.execute("DROP FUNCTION change_atlas_lock_event_versions(bigint[])")
    op.execute("DROP FUNCTION change_atlas_reject_accepted_source_link_mutation()")
    op.execute("DROP FUNCTION change_atlas_reject_accepted_geometry_insert()")
    op.execute("DROP FUNCTION change_atlas_reject_event_version_identity_mutation()")
    op.execute("DROP FUNCTION change_atlas_reject_evidence_mutation()")
