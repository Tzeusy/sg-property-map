"""add Change Atlas claim relation proposals

Revision ID: c8d9e0f1a2b3
Revises: b7c8d9e0f1a2
Create Date: 2026-07-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8d9e0f1a2b3"
down_revision: str | Sequence[str] | None = "b7c8d9e0f1a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_atlas_claim_relation_proposals",
        sa.Column("proposal_id", sa.String(64), primary_key=True),
        sa.Column("proposal_kind", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("source_revision_sha256", sa.String(64), nullable=False),
        sa.Column("prior_source_revision_sha256", sa.String(64), nullable=False),
        sa.Column(
            "proposed_claim_id",
            sa.String(64),
            sa.ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
        ),
        sa.Column(
            "target_claim_id",
            sa.String(64),
            sa.ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "removed_claim_evidence_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "change_atlas_proposed_claim_evidence.id", ondelete="RESTRICT"
            ),
        ),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "proposal_id ~ '^[0-9a-f]{64}$' AND source_id <> '' AND "
            "source_revision_sha256 ~ '^[0-9a-f]{64}$' AND "
            "prior_source_revision_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_claim_relation_proposal_identity",
        ),
        sa.CheckConstraint(
            "proposal_kind IN ('duplicate','contradiction','retraction')",
            name="ck_change_atlas_claim_relation_proposal_kind",
        ),
        sa.CheckConstraint(
            "state IN ('needs_review','approved','rejected')",
            name="ck_change_atlas_claim_relation_proposal_state",
        ),
        sa.CheckConstraint(
            "((proposal_kind IN ('duplicate','contradiction') AND "
            "proposed_claim_id IS NOT NULL AND removed_claim_evidence_id IS NULL) OR "
            "(proposal_kind = 'retraction' AND proposed_claim_id IS NULL AND "
            "removed_claim_evidence_id IS NOT NULL))",
            name="ck_change_atlas_claim_relation_proposal_shape",
        ),
        sa.CheckConstraint(
            "proposed_claim_id IS NULL OR proposed_claim_id <> target_claim_id",
            name="ck_change_atlas_claim_relation_proposal_distinct_claims",
        ),
    )
    op.create_index(
        "ix_change_atlas_claim_relation_proposals_review",
        "change_atlas_claim_relation_proposals",
        ["state", "created_at"],
    )
    op.create_index(
        "ix_change_atlas_claim_relation_proposals_revision",
        "change_atlas_claim_relation_proposals",
        ["source_id", "source_revision_sha256"],
    )
    op.create_table(
        "change_atlas_claim_relation_review_decisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "proposal_id",
            sa.String(64),
            sa.ForeignKey(
                "change_atlas_claim_relation_proposals.proposal_id", ondelete="RESTRICT"
            ),
            nullable=False,
        ),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("reviewer_id", sa.String(), nullable=False),
        sa.Column("reviewer_role", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' AND "
            "reviewer_role <> '' AND reason <> ''",
            name="ck_change_atlas_claim_relation_review_identity",
        ),
        sa.UniqueConstraint(
            "proposal_id", name="uq_change_atlas_claim_relation_review_proposal"
        ),
    )
    op.create_index(
        "ix_change_atlas_claim_relation_reviews_reviewer",
        "change_atlas_claim_relation_review_decisions",
        ["reviewer_id", "decided_at"],
    )
    _create_review_triggers()


def _create_review_triggers() -> None:
    op.execute(
        """
        CREATE FUNCTION change_atlas_validate_claim_relation_lineage() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM change_atlas_normalized_documents d
                JOIN change_atlas_source_releases r ON r.id = d.source_release_id
                WHERE r.source_id = NEW.source_id
                  AND d.normalized_sha256 = NEW.source_revision_sha256
            ) OR NOT EXISTS (
                SELECT 1 FROM change_atlas_normalized_documents d
                JOIN change_atlas_source_releases r ON r.id = d.source_release_id
                WHERE r.source_id = NEW.source_id
                  AND d.normalized_sha256 = NEW.prior_source_revision_sha256
            ) THEN
                RAISE EXCEPTION 'claim relation source revision lineage is incomplete'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM change_atlas_proposed_claims c
                JOIN change_atlas_extraction_work w ON w.id = c.work_id
                JOIN change_atlas_review_decisions review
                  ON review.claim_id = c.claim_id AND review.decision = 'approved'
                WHERE c.claim_id = NEW.target_claim_id
                  AND c.review_state = 'approved'
                  AND w.source_id = NEW.source_id
                  AND w.document_revision_sha256 = NEW.prior_source_revision_sha256
            ) THEN
                RAISE EXCEPTION
                    'claim relation target claim is not approved in prior source revision'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF NEW.proposed_claim_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM change_atlas_proposed_claims c
                JOIN change_atlas_extraction_work w ON w.id = c.work_id
                WHERE c.claim_id = NEW.proposed_claim_id
                  AND c.review_state = 'needs_review'
                  AND w.source_id = NEW.source_id
                  AND w.document_revision_sha256 = NEW.source_revision_sha256
            ) THEN
                RAISE EXCEPTION
                    'claim relation current claim is not awaiting review in current source revision'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF NEW.removed_claim_evidence_id IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM change_atlas_proposed_claim_evidence e
                JOIN change_atlas_evidence_blocks b ON b.id = e.evidence_block_id
                JOIN change_atlas_normalized_documents d ON d.id = b.normalized_document_id
                JOIN change_atlas_source_releases r ON r.id = d.source_release_id
                WHERE e.id = NEW.removed_claim_evidence_id
                  AND e.claim_id = NEW.target_claim_id
                  AND r.source_id = NEW.source_id
                  AND d.normalized_sha256 = NEW.prior_source_revision_sha256
            ) THEN
                RAISE EXCEPTION 'removed evidence is outside target claim revision lineage'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_claim_relation_proposals_validate_lineage "
        "BEFORE INSERT ON change_atlas_claim_relation_proposals FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_validate_claim_relation_lineage()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_validate_claim_relation_review() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE current_state text;
        BEGIN
            SELECT state INTO current_state
            FROM change_atlas_claim_relation_proposals
            WHERE proposal_id = NEW.proposal_id FOR UPDATE;
            IF current_state IS NULL OR current_state <> 'needs_review' THEN
                RAISE EXCEPTION 'claim relation proposal is not eligible for human review'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_claim_relation_reviews_validate "
        "BEFORE INSERT ON change_atlas_claim_relation_review_decisions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_validate_claim_relation_review()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_preserve_claim_relation_proposal() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'claim relation proposal is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF (OLD.proposal_id, OLD.proposal_kind, OLD.source_id,
                OLD.source_revision_sha256, OLD.prior_source_revision_sha256,
                OLD.proposed_claim_id, OLD.target_claim_id,
                OLD.removed_claim_evidence_id, OLD.created_at)
               IS DISTINCT FROM
               (NEW.proposal_id, NEW.proposal_kind, NEW.source_id,
                NEW.source_revision_sha256, NEW.prior_source_revision_sha256,
                NEW.proposed_claim_id, NEW.target_claim_id,
                NEW.removed_claim_evidence_id, NEW.created_at) THEN
                RAISE EXCEPTION 'original claim relation proposal is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF OLD.state <> NEW.state AND NOT EXISTS (
                SELECT 1 FROM change_atlas_claim_relation_review_decisions d
                WHERE d.proposal_id = OLD.proposal_id AND d.decision = NEW.state
            ) THEN
                RAISE EXCEPTION 'state transition requires immutable human review'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF OLD.state IN ('approved','rejected') THEN
                RAISE EXCEPTION 'terminal claim relation review state is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_claim_relation_proposals_immutable "
        "BEFORE UPDATE OR DELETE ON change_atlas_claim_relation_proposals FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_preserve_claim_relation_proposal()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_apply_claim_relation_review() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE change_atlas_claim_relation_proposals
            SET state = NEW.decision WHERE proposal_id = NEW.proposal_id;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_claim_relation_reviews_apply "
        "AFTER INSERT ON change_atlas_claim_relation_review_decisions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_apply_claim_relation_review()"
    )
    op.execute(
        "CREATE TRIGGER change_atlas_claim_relation_reviews_immutable "
        "BEFORE UPDATE OR DELETE ON change_atlas_claim_relation_review_decisions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_extraction_reject_mutation()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_claim_relation_reviews_immutable "
        "ON change_atlas_claim_relation_review_decisions"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_claim_relation_reviews_apply "
        "ON change_atlas_claim_relation_review_decisions"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_apply_claim_relation_review()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_claim_relation_proposals_immutable "
        "ON change_atlas_claim_relation_proposals"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_preserve_claim_relation_proposal()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_claim_relation_reviews_validate "
        "ON change_atlas_claim_relation_review_decisions"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_validate_claim_relation_review()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_claim_relation_proposals_validate_lineage "
        "ON change_atlas_claim_relation_proposals"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_validate_claim_relation_lineage()")
    op.drop_index(
        "ix_change_atlas_claim_relation_reviews_reviewer",
        table_name="change_atlas_claim_relation_review_decisions",
    )
    op.drop_table("change_atlas_claim_relation_review_decisions")
    op.drop_index(
        "ix_change_atlas_claim_relation_proposals_revision",
        table_name="change_atlas_claim_relation_proposals",
    )
    op.drop_index(
        "ix_change_atlas_claim_relation_proposals_review",
        table_name="change_atlas_claim_relation_proposals",
    )
    op.drop_table("change_atlas_claim_relation_proposals")
