"""add Change Atlas extraction and review lineage

Revision ID: b7c8d9e0f1a2
Revises: 6a7b8c9d0e1f
Create Date: 2026-07-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7c8d9e0f1a2"
down_revision: str | Sequence[str] | None = "6a7b8c9d0e1f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_atlas_normalized_documents",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "source_release_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_source_releases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("normalizer_version", sa.String(), nullable=False),
        sa.Column("normalized_sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("diagnostic", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "normalizer_version <> '' AND normalized_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_normalized_document_identity",
        ),
        sa.CheckConstraint(
            "status IN ('ready','mapping_failed')",
            name="ck_change_atlas_normalized_document_status",
        ),
        sa.CheckConstraint(
            "(status = 'ready' AND diagnostic IS NULL) OR "
            "(status = 'mapping_failed' AND diagnostic IS NOT NULL)",
            name="ck_change_atlas_normalized_document_diagnostic",
        ),
        sa.UniqueConstraint(
            "source_release_id",
            "normalizer_version",
            name="uq_change_atlas_normalized_document_version",
        ),
    )
    op.create_index(
        "ix_change_atlas_normalized_documents_hash",
        "change_atlas_normalized_documents",
        ["normalized_sha256", "normalizer_version"],
    )

    op.create_table(
        "change_atlas_evidence_blocks",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "normalized_document_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_normalized_documents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("structural_id", sa.String(64), nullable=False),
        sa.Column("structural_path", sa.String(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("normalized_text", sa.Text(), nullable=False),
        sa.Column("source_mapping", postgresql.JSONB(), nullable=False),
        sa.Column("source_start", sa.Integer(), nullable=False),
        sa.Column("source_end", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "structural_id ~ '^[0-9a-f]{64}$' AND content_sha256 ~ '^[0-9a-f]{64}$' "
            "AND structural_path <> ''",
            name="ck_change_atlas_evidence_block_identity",
        ),
        sa.CheckConstraint(
            "normalized_text <> '' AND source_start >= 0 AND source_end > source_start "
            "AND jsonb_typeof(source_mapping) = 'object' AND source_mapping <> '{}'::jsonb",
            name="ck_change_atlas_evidence_block_mapping",
        ),
        sa.UniqueConstraint(
            "normalized_document_id",
            "structural_path",
            name="uq_change_atlas_evidence_block_path",
        ),
        sa.UniqueConstraint(
            "id", "structural_id", name="uq_change_atlas_evidence_block_id_structural"
        ),
    )
    op.create_index(
        "ix_change_atlas_evidence_blocks_structural",
        "change_atlas_evidence_blocks",
        ["structural_id", "content_sha256"],
    )

    op.create_table(
        "change_atlas_extraction_work",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("work_key", sa.String(64), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("source_run_key", sa.String(), nullable=False),
        sa.Column("evidence_block_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence_structural_id", sa.String(64), nullable=False),
        sa.Column("document_revision_sha256", sa.String(64), nullable=False),
        sa.Column("contract_identity", postgresql.JSONB(), nullable=False),
        sa.Column(
            "context_before",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "context_after",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("lease_owner", sa.String()),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("deferred_reason", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["evidence_block_id", "evidence_structural_id"],
            ["change_atlas_evidence_blocks.id", "change_atlas_evidence_blocks.structural_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_extraction_work_evidence",
        ),
        sa.CheckConstraint(
            "work_key ~ '^[0-9a-f]{64}$' AND source_id <> '' AND source_run_key <> '' "
            "AND document_revision_sha256 ~ '^[0-9a-f]{64}$' "
            "AND jsonb_typeof(contract_identity) = 'object' AND contract_identity <> '{}'::jsonb "
            "AND jsonb_typeof(context_before) = 'array' "
            "AND jsonb_typeof(context_after) = 'array'",
            name="ck_change_atlas_extraction_work_identity",
        ),
        sa.CheckConstraint(
            "state IN ('queued','running','provider_succeeded','needs_review',"
            "'validation_failed','provider_failed','budget_deferred')",
            name="ck_change_atlas_extraction_work_state",
        ),
        sa.CheckConstraint(
            "(state = 'running' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR "
            "(state <> 'running' AND lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="ck_change_atlas_extraction_work_lease",
        ),
        sa.CheckConstraint(
            "(state = 'budget_deferred' AND deferred_reason IS NOT NULL) OR "
            "(state <> 'budget_deferred' AND deferred_reason IS NULL)",
            name="ck_change_atlas_extraction_work_deferral",
        ),
        sa.UniqueConstraint("work_key", name="uq_change_atlas_extraction_work_key"),
    )
    op.create_index(
        "ix_change_atlas_extraction_work_state",
        "change_atlas_extraction_work",
        ["state", "lease_expires_at"],
    )
    op.create_index(
        "ix_change_atlas_extraction_work_source",
        "change_atlas_extraction_work",
        ["source_id", "created_at"],
    )

    op.create_table(
        "change_atlas_extraction_reuse",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "work_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("document_revision_sha256", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "document_revision_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_extraction_reuse_revision",
        ),
        sa.UniqueConstraint(
            "work_id",
            "document_revision_sha256",
            name="uq_change_atlas_extraction_reuse_revision",
        ),
    )
    op.create_index(
        "ix_change_atlas_extraction_reuse_work",
        "change_atlas_extraction_reuse",
        ["work_id", "created_at"],
    )

    op.create_table(
        "change_atlas_extraction_budget_reservations",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "work_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("invocation_kind", sa.String(), nullable=False),
        sa.Column("estimated_input_tokens", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_sgd", sa.Numeric(18, 8)),
        sa.Column("actual_input_tokens", sa.Integer()),
        sa.Column("actual_cost_sgd", sa.Numeric(18, 8)),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "invocation_kind IN ('extract','repair') AND estimated_input_tokens >= 0 AND "
            "(estimated_cost_sgd IS NULL OR estimated_cost_sgd >= 0) AND "
            "(actual_input_tokens IS NULL OR actual_input_tokens >= 0) AND "
            "(actual_cost_sgd IS NULL OR actual_cost_sgd >= 0) AND "
            "state IN ('reserved','reconciled')",
            name="ck_change_atlas_extraction_budget_reservation",
        ),
    )
    op.create_index(
        "ix_change_atlas_extraction_budget_reservations_work",
        "change_atlas_extraction_budget_reservations",
        ["work_id", "created_at"],
    )

    op.create_table(
        "change_atlas_extraction_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "work_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "budget_reservation_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "change_atlas_extraction_budget_reservations.id", ondelete="RESTRICT"
            ),
            nullable=False,
            unique=True,
        ),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("invocation_kind", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("resolved_provider", sa.String(), nullable=False),
        sa.Column("resolved_model", sa.String(), nullable=False),
        sa.Column("raw_response", postgresql.JSONB()),
        sa.Column("error_code", sa.String()),
        sa.Column("error_message", sa.Text()),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("call_cost", sa.Numeric(18, 8)),
        sa.Column("currency", sa.String(3)),
        sa.Column("pricing_version", sa.String()),
        sa.Column("pricing_provenance", postgresql.JSONB(), nullable=False),
        sa.Column("repair_of_attempt_id", sa.BigInteger()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "attempt_number > 0 AND invocation_kind IN ('extract','repair') AND "
            "resolved_provider <> '' AND resolved_model <> '' AND "
            "state IN ('provider_succeeded','provider_failed','schema_failed')",
            name="ck_change_atlas_extraction_attempt_state",
        ),
        sa.CheckConstraint(
            "(input_tokens IS NULL OR input_tokens >= 0) AND "
            "(output_tokens IS NULL OR output_tokens >= 0) AND "
            "((call_cost IS NULL AND currency IS NULL AND pricing_version IS NULL) OR "
            "(call_cost >= 0 AND currency ~ '^[A-Z]{3}$' AND pricing_version <> '')) AND "
            "jsonb_typeof(pricing_provenance) = 'object'",
            name="ck_change_atlas_extraction_attempt_usage",
        ),
        sa.CheckConstraint(
            "((invocation_kind = 'extract' AND repair_of_attempt_id IS NULL) OR "
            "(invocation_kind = 'repair' AND repair_of_attempt_id IS NOT NULL)) AND "
            "(repair_of_attempt_id IS NULL OR repair_of_attempt_id <> id)",
            name="ck_change_atlas_extraction_attempt_repair",
        ),
        sa.CheckConstraint(
            "(state = 'provider_succeeded' AND raw_response IS NOT NULL AND error_message IS NULL) "
            "OR (state <> 'provider_succeeded' AND error_message IS NOT NULL)",
            name="ck_change_atlas_extraction_attempt_result",
        ),
        sa.ForeignKeyConstraint(
            ["repair_of_attempt_id", "work_id"],
            ["change_atlas_extraction_attempts.id", "change_atlas_extraction_attempts.work_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_extraction_attempt_repair_work",
        ),
        sa.UniqueConstraint(
            "work_id", "attempt_number", name="uq_change_atlas_extraction_attempt_number"
        ),
        sa.UniqueConstraint(
            "id", "work_id", name="uq_change_atlas_extraction_attempt_id_work"
        ),
    )
    op.create_index(
        "ix_change_atlas_extraction_attempts_work",
        "change_atlas_extraction_attempts",
        ["work_id", "attempt_number"],
    )

    op.create_table(
        "change_atlas_proposed_claims",
        sa.Column("claim_id", sa.String(64), primary_key=True),
        sa.Column(
            "work_id",
            sa.BigInteger(),
            sa.ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("attempt_id", sa.BigInteger(), nullable=False),
        sa.Column("claim_type", sa.String(), nullable=False),
        sa.Column("proposed_value", postgresql.JSONB(), nullable=False),
        sa.Column("semantic_fingerprint", sa.String(64), nullable=False),
        sa.Column("review_state", sa.String(), nullable=False),
        sa.Column("validation_outcomes", postgresql.JSONB(), nullable=False),
        sa.Column("contradiction_claim_id", sa.String(64)),
        sa.Column("duplicate_of_claim_id", sa.String(64)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id", "work_id"],
            ["change_atlas_extraction_attempts.id", "change_atlas_extraction_attempts.work_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_attempt_work",
        ),
        sa.ForeignKeyConstraint(
            ["contradiction_claim_id"],
            ["change_atlas_proposed_claims.claim_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_contradiction",
        ),
        sa.ForeignKeyConstraint(
            ["duplicate_of_claim_id"],
            ["change_atlas_proposed_claims.claim_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_duplicate",
        ),
        sa.CheckConstraint(
            "claim_id ~ '^[0-9a-f]{64}$' AND semantic_fingerprint ~ '^[0-9a-f]{64}$' "
            "AND claim_type <> '' AND jsonb_typeof(proposed_value) = 'object'",
            name="ck_change_atlas_proposed_claim_identity",
        ),
        sa.CheckConstraint(
            "review_state IN "
            "('validation_failed','needs_review','approved','rejected','superseded')",
            name="ck_change_atlas_proposed_claim_review_state",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(validation_outcomes) = 'object'",
            name="ck_change_atlas_proposed_claim_validation",
        ),
        sa.CheckConstraint(
            "contradiction_claim_id IS NULL OR contradiction_claim_id <> claim_id",
            name="ck_change_atlas_proposed_claim_contradiction",
        ),
        sa.CheckConstraint(
            "duplicate_of_claim_id IS NULL OR duplicate_of_claim_id <> claim_id",
            name="ck_change_atlas_proposed_claim_duplicate",
        ),
    )
    op.create_index(
        "ix_change_atlas_proposed_claims_review",
        "change_atlas_proposed_claims",
        ["review_state", "created_at"],
    )
    op.create_index(
        "ix_change_atlas_proposed_claims_semantic",
        "change_atlas_proposed_claims",
        ["semantic_fingerprint", "review_state"],
    )

    op.create_table(
        "change_atlas_proposed_claim_evidence",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "claim_id",
            sa.String(64),
            sa.ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("evidence_block_id", sa.BigInteger(), nullable=False),
        sa.Column("evidence_structural_id", sa.String(64), nullable=False),
        sa.Column("start_offset", sa.Integer(), nullable=False),
        sa.Column("end_offset", sa.Integer(), nullable=False),
        sa.Column("exact_quote", sa.Text(), nullable=False),
        sa.Column("quote_sha256", sa.String(64), nullable=False),
        sa.Column("source_mapping", postgresql.JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["evidence_block_id", "evidence_structural_id"],
            ["change_atlas_evidence_blocks.id", "change_atlas_evidence_blocks.structural_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_evidence_block",
        ),
        sa.CheckConstraint(
            "start_offset >= 0 AND end_offset > start_offset",
            name="ck_change_atlas_proposed_claim_evidence_offsets",
        ),
        sa.CheckConstraint(
            "exact_quote <> '' AND quote_sha256 ~ '^[0-9a-f]{64}$' AND "
            "jsonb_typeof(source_mapping) = 'object' AND source_mapping <> '{}'::jsonb",
            name="ck_change_atlas_proposed_claim_evidence_quote",
        ),
        sa.UniqueConstraint(
            "claim_id",
            "evidence_block_id",
            "start_offset",
            "end_offset",
            name="uq_change_atlas_proposed_claim_evidence_span",
        ),
    )
    op.create_index(
        "ix_change_atlas_proposed_claim_evidence_claim",
        "change_atlas_proposed_claim_evidence",
        ["claim_id", "evidence_block_id"],
    )

    op.create_table(
        "change_atlas_review_decisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "claim_id",
            sa.String(64),
            sa.ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("reviewer_id", sa.String(), nullable=False),
        sa.Column("reviewer_role", sa.String(), nullable=False),
        sa.Column("original_value", postgresql.JSONB(), nullable=False),
        sa.Column("decided_value", postgresql.JSONB()),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' "
            "AND reviewer_role <> '' AND reason <> ''",
            name="ck_change_atlas_review_decision_identity",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(original_value) = 'object' AND "
            "((decision = 'approved' AND decided_value IS NOT NULL) OR "
            "(decision = 'rejected' AND decided_value IS NULL))",
            name="ck_change_atlas_review_decision_value",
        ),
        sa.UniqueConstraint("claim_id", name="uq_change_atlas_review_decision_claim"),
    )
    op.create_index(
        "ix_change_atlas_review_decisions_reviewer",
        "change_atlas_review_decisions",
        ["reviewer_id", "decided_at"],
    )

    _create_immutable_lineage_triggers()


def _create_immutable_lineage_triggers() -> None:
    op.execute(
        """
        CREATE FUNCTION change_atlas_validate_exact_evidence() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            block_text text;
            block_mapping jsonb;
        BEGIN
            SELECT normalized_text, source_mapping INTO block_text, block_mapping
            FROM change_atlas_evidence_blocks WHERE id = NEW.evidence_block_id;
            IF block_text IS NULL OR substring(block_text FROM NEW.start_offset + 1
                         FOR NEW.end_offset - NEW.start_offset) <> NEW.exact_quote THEN
                RAISE EXCEPTION 'claim evidence does not exactly match normalized block'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF block_mapping IS NULL OR block_mapping <> NEW.source_mapping THEN
                RAISE EXCEPTION 'claim evidence source mapping does not match normalized block'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF encode(sha256(convert_to(NEW.exact_quote, 'UTF8')), 'hex') <> NEW.quote_sha256 THEN
                RAISE EXCEPTION 'claim evidence quote hash does not match exact quote'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_proposed_claim_evidence_exact "
        "BEFORE INSERT OR UPDATE ON change_atlas_proposed_claim_evidence FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_validate_exact_evidence()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_validate_review_decision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
            proposal jsonb;
            current_state text;
        BEGIN
            SELECT proposed_value, review_state INTO proposal, current_state
            FROM change_atlas_proposed_claims WHERE claim_id = NEW.claim_id FOR UPDATE;
            IF current_state IS NULL OR current_state <> 'needs_review' THEN
                RAISE EXCEPTION 'claim is not eligible for terminal review'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF proposal IS NULL OR proposal <> NEW.original_value THEN
                RAISE EXCEPTION 'review original value does not match immutable proposal'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_review_decisions_validate "
        "BEFORE INSERT ON change_atlas_review_decisions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_validate_review_decision()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_extraction_reject_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is immutable', TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$
        """
    )
    for table in (
        "change_atlas_normalized_documents",
        "change_atlas_evidence_blocks",
        "change_atlas_extraction_attempts",
        "change_atlas_proposed_claim_evidence",
        "change_atlas_review_decisions",
    ):
        op.execute(
            f"CREATE TRIGGER {table}_immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION change_atlas_extraction_reject_mutation()"
        )
    op.execute(
        """
        CREATE FUNCTION change_atlas_claim_preserve_proposal() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'change_atlas_proposed_claims is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF (OLD.claim_id, OLD.work_id, OLD.attempt_id, OLD.claim_type,
                OLD.proposed_value, OLD.semantic_fingerprint, OLD.validation_outcomes,
                OLD.contradiction_claim_id, OLD.duplicate_of_claim_id, OLD.created_at)
               IS DISTINCT FROM
               (NEW.claim_id, NEW.work_id, NEW.attempt_id, NEW.claim_type,
                NEW.proposed_value, NEW.semantic_fingerprint, NEW.validation_outcomes,
                NEW.contradiction_claim_id, NEW.duplicate_of_claim_id, NEW.created_at) THEN
                RAISE EXCEPTION 'original proposed claim is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF OLD.review_state IN ('approved','rejected','superseded') THEN
                RAISE EXCEPTION 'terminal review state is immutable'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            IF OLD.review_state <> NEW.review_state AND NOT EXISTS (
                SELECT 1 FROM change_atlas_review_decisions d
                WHERE d.claim_id = OLD.claim_id AND d.decision = NEW.review_state
            ) THEN
                RAISE EXCEPTION 'review state transition requires immutable decision lineage'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_proposed_claims_preserve_proposal "
        "BEFORE UPDATE OR DELETE ON change_atlas_proposed_claims FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_claim_preserve_proposal()"
    )
    op.execute(
        """
        CREATE FUNCTION change_atlas_apply_review_decision() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE change_atlas_proposed_claims
            SET review_state = NEW.decision
            WHERE claim_id = NEW.claim_id;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER change_atlas_review_decisions_apply "
        "AFTER INSERT ON change_atlas_review_decisions FOR EACH ROW "
        "EXECUTE FUNCTION change_atlas_apply_review_decision()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_review_decisions_apply "
        "ON change_atlas_review_decisions"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_apply_review_decision()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_proposed_claims_preserve_proposal "
        "ON change_atlas_proposed_claims"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_claim_preserve_proposal()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_review_decisions_validate "
        "ON change_atlas_review_decisions"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_validate_review_decision()")
    op.execute(
        "DROP TRIGGER IF EXISTS change_atlas_proposed_claim_evidence_exact "
        "ON change_atlas_proposed_claim_evidence"
    )
    op.execute("DROP FUNCTION IF EXISTS change_atlas_validate_exact_evidence()")
    for table in (
        "change_atlas_review_decisions",
        "change_atlas_proposed_claim_evidence",
        "change_atlas_extraction_attempts",
        "change_atlas_evidence_blocks",
        "change_atlas_normalized_documents",
    ):
        op.execute(f"DROP TRIGGER IF EXISTS {table}_immutable ON {table}")
    op.execute("DROP FUNCTION IF EXISTS change_atlas_extraction_reject_mutation()")

    op.drop_index(
        "ix_change_atlas_review_decisions_reviewer",
        table_name="change_atlas_review_decisions",
    )
    op.drop_table("change_atlas_review_decisions")
    op.drop_index(
        "ix_change_atlas_proposed_claim_evidence_claim",
        table_name="change_atlas_proposed_claim_evidence",
    )
    op.drop_table("change_atlas_proposed_claim_evidence")
    op.drop_index(
        "ix_change_atlas_proposed_claims_semantic",
        table_name="change_atlas_proposed_claims",
    )
    op.drop_index(
        "ix_change_atlas_proposed_claims_review",
        table_name="change_atlas_proposed_claims",
    )
    op.drop_table("change_atlas_proposed_claims")
    op.drop_index(
        "ix_change_atlas_extraction_attempts_work",
        table_name="change_atlas_extraction_attempts",
    )
    op.drop_table("change_atlas_extraction_attempts")
    op.drop_index(
        "ix_change_atlas_extraction_budget_reservations_work",
        table_name="change_atlas_extraction_budget_reservations",
    )
    op.drop_table("change_atlas_extraction_budget_reservations")
    op.drop_index(
        "ix_change_atlas_extraction_work_source",
        table_name="change_atlas_extraction_work",
    )
    op.drop_index(
        "ix_change_atlas_extraction_reuse_work",
        table_name="change_atlas_extraction_reuse",
    )
    op.drop_table("change_atlas_extraction_reuse")
    op.drop_index(
        "ix_change_atlas_extraction_work_state",
        table_name="change_atlas_extraction_work",
    )
    op.drop_table("change_atlas_extraction_work")
    op.drop_index(
        "ix_change_atlas_evidence_blocks_structural",
        table_name="change_atlas_evidence_blocks",
    )
    op.drop_table("change_atlas_evidence_blocks")
    op.drop_index(
        "ix_change_atlas_normalized_documents_hash",
        table_name="change_atlas_normalized_documents",
    )
    op.drop_table("change_atlas_normalized_documents")
