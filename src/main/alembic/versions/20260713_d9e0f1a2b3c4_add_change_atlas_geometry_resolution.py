"""add Change Atlas geometry resolution and review lineage

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-07-13
"""

# ruff: noqa: E501  -- SQL constraint expressions remain reviewable as complete clauses.

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d9e0f1a2b3c4"
down_revision: str | Sequence[str] | None = "c8d9e0f1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column("evidence_class", sa.String(), nullable=True),
    )
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column("source_map_reference", sa.String(), nullable=True),
    )
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column("control_point_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column("positional_accuracy_m", sa.Float(), nullable=True),
    )
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column(
            "validation_results",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "change_atlas_geometry_versions",
        sa.Column("supersedes_geometry_id", sa.BigInteger(), nullable=True),
    )
    op.execute(
        "UPDATE change_atlas_geometry_versions SET "
        "evidence_class = CASE WHEN geometry_method IN ('official_gis','official_coordinate') "
        "THEN 'official' ELSE 'derived' END, "
        "validation_results = jsonb_build_object("
        "'singapore_bounds','legacy_unverified','crs','pass','topology','pass','source_linkage','pass')"
    )
    op.alter_column(
        "change_atlas_geometry_versions",
        "evidence_class",
        nullable=False,
        server_default="official",
    )
    op.alter_column(
        "change_atlas_geometry_versions",
        "validation_results",
        server_default=sa.text(
            "jsonb_build_object('singapore_bounds','legacy_unverified','crs','pass','topology','pass','source_linkage','pass')"
        ),
    )
    op.create_foreign_key(
        "fk_ca_geometry_supersedes",
        "change_atlas_geometry_versions",
        "change_atlas_geometry_versions",
        ["supersedes_geometry_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_change_atlas_geometry_versions_supersedes",
        "change_atlas_geometry_versions",
        ["supersedes_geometry_id"],
    )
    op.create_check_constraint(
        "ck_ca_geometry_evidence_class_method",
        "change_atlas_geometry_versions",
        "(evidence_class = 'official' AND geometry_method IN ('official_gis','official_coordinate')) OR "
        "(evidence_class = 'derived' AND geometry_method IN ('matched_official_parcel','geocoded','digitised','derived'))",
    )
    op.create_check_constraint(
        "ck_ca_geometry_derived_requires_review",
        "change_atlas_geometry_versions",
        "evidence_class = 'official' OR review_state <> 'not_required'",
    )
    op.create_check_constraint(
        "ck_ca_geometry_singapore_bounds",
        "change_atlas_geometry_versions",
        "ST_XMin(Box3D(geometry)) >= 103.5 AND ST_XMax(Box3D(geometry)) <= 104.5 AND "
        "ST_YMin(Box3D(geometry)) >= 1.0 AND ST_YMax(Box3D(geometry)) <= 1.6",
    )
    op.create_check_constraint(
        "ck_ca_geometry_derivation_evidence",
        "change_atlas_geometry_versions",
        "control_point_count >= 0 AND (positional_accuracy_m IS NULL OR positional_accuracy_m > 0) AND "
        "jsonb_typeof(validation_results) = 'object' AND validation_results ?& "
        "ARRAY['singapore_bounds','crs','topology','source_linkage'] AND "
        "(evidence_class = 'official' OR "
        "(source_map_reference IS NOT NULL AND source_map_reference <> '' AND positional_accuracy_m IS NOT NULL)) AND "
        "(geometry_method <> 'digitised' OR control_point_count >= 3) AND "
        "(geometry_method <> 'geocoded' OR GeometryType(geometry) IN ('POINT','MULTIPOINT')) AND "
        "(supersedes_geometry_id IS NULL OR supersedes_geometry_id <> id)",
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_validate_geometry_supersession() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            current_event_id bigint;
            prior_event_id bigint;
            prior_role text;
            prior_is_accepted boolean;
        BEGIN
            IF NEW.supersedes_geometry_id IS NULL THEN
                RETURN NEW;
            END IF;
            SELECT event_id INTO current_event_id
            FROM change_atlas_event_versions WHERE id = NEW.event_version_id;
            SELECT event_version.event_id, prior.geometry_role,
                   prior.review_state IN ('approved','not_required') AND prior.accepted_at IS NOT NULL
            INTO prior_event_id, prior_role, prior_is_accepted
            FROM change_atlas_geometry_versions AS prior
            JOIN change_atlas_event_versions AS event_version
              ON event_version.id = prior.event_version_id
            WHERE prior.id = NEW.supersedes_geometry_id;
            IF prior_event_id IS NULL
               OR prior_event_id IS DISTINCT FROM current_event_id
               OR prior_role IS DISTINCT FROM NEW.geometry_role
               OR NOT prior_is_accepted THEN
                RAISE EXCEPTION 'geometry correction must supersede accepted geometry for the same event and role'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_geometry_supersession_valid "
        "BEFORE INSERT OR UPDATE OF supersedes_geometry_id, event_version_id, geometry_role "
        "ON change_atlas_geometry_versions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_validate_geometry_supersession()"
    )

    op.create_table(
        "change_atlas_geometry_review_decisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "geometry_version_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_geometry_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("reviewer_id", sa.String(), nullable=False),
        sa.Column("reviewer_role", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("candidate_snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' AND reviewer_role <> '' "
            "AND reason <> '' AND jsonb_typeof(candidate_snapshot) = 'object'",
            name="ck_ca_geometry_review_decision",
        ),
        sa.UniqueConstraint("geometry_version_id", name="uq_ca_geometry_review_decision_geometry"),
    )
    op.create_index(
        "ix_ca_geometry_review_decisions_reviewer",
        "change_atlas_geometry_review_decisions",
        ["reviewer_id", "decided_at"],
    )
    op.execute(
        "CREATE TRIGGER change_atlas_geometry_review_decisions_immutable "
        "BEFORE UPDATE OR DELETE ON change_atlas_geometry_review_decisions "
        "FOR EACH ROW EXECUTE FUNCTION change_atlas_reject_evidence_mutation()"
    )


def downgrade() -> None:
    op.drop_table("change_atlas_geometry_review_decisions")
    op.execute(
        "DROP TRIGGER change_atlas_geometry_supersession_valid ON change_atlas_geometry_versions"
    )
    op.execute("DROP FUNCTION change_atlas_validate_geometry_supersession()")
    op.drop_constraint(
        "ck_ca_geometry_derivation_evidence", "change_atlas_geometry_versions", type_="check"
    )
    op.drop_constraint(
        "ck_ca_geometry_singapore_bounds", "change_atlas_geometry_versions", type_="check"
    )
    op.drop_constraint(
        "ck_ca_geometry_derived_requires_review", "change_atlas_geometry_versions", type_="check"
    )
    op.drop_constraint(
        "ck_ca_geometry_evidence_class_method", "change_atlas_geometry_versions", type_="check"
    )
    op.drop_index(
        "ix_change_atlas_geometry_versions_supersedes",
        table_name="change_atlas_geometry_versions",
    )
    op.drop_constraint(
        "fk_ca_geometry_supersedes", "change_atlas_geometry_versions", type_="foreignkey"
    )
    for column in (
        "supersedes_geometry_id",
        "validation_results",
        "positional_accuracy_m",
        "control_point_count",
        "source_map_reference",
        "evidence_class",
    ):
        op.drop_column("change_atlas_geometry_versions", column)
