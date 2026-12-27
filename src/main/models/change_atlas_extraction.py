"""Durable quarantine and review lineage for Change Atlas assisted extraction."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from main.models.base import Base


class ChangeAtlasNormalizedDocument(Base):
    __tablename__ = "change_atlas_normalized_documents"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_release_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_source_releases.id", ondelete="RESTRICT"),
        nullable=False,
    )
    normalizer_version: Mapped[str] = mapped_column(String, nullable=False)
    normalized_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    diagnostic: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    blocks: Mapped[list[ChangeAtlasEvidenceBlock]] = relationship(back_populates="document")

    __table_args__ = (
        CheckConstraint(
            "normalizer_version <> '' AND normalized_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_normalized_document_identity",
        ),
        CheckConstraint(
            "status IN ('ready','mapping_failed')",
            name="ck_change_atlas_normalized_document_status",
        ),
        CheckConstraint(
            "(status = 'ready' AND diagnostic IS NULL) OR "
            "(status = 'mapping_failed' AND diagnostic IS NOT NULL)",
            name="ck_change_atlas_normalized_document_diagnostic",
        ),
        UniqueConstraint(
            "source_release_id",
            "normalizer_version",
            name="uq_change_atlas_normalized_document_version",
        ),
        Index(
            "ix_change_atlas_normalized_documents_hash",
            "normalized_sha256",
            "normalizer_version",
        ),
    )


class ChangeAtlasEvidenceBlock(Base):
    __tablename__ = "change_atlas_evidence_blocks"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    normalized_document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_normalized_documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    structural_id: Mapped[str] = mapped_column(String(64), nullable=False)
    structural_path: Mapped[str] = mapped_column(String, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    normalized_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    source_start: Mapped[int] = mapped_column(Integer, nullable=False)
    source_end: Mapped[int] = mapped_column(Integer, nullable=False)

    document: Mapped[ChangeAtlasNormalizedDocument] = relationship(back_populates="blocks")

    __table_args__ = (
        CheckConstraint(
            "structural_id ~ '^[0-9a-f]{64}$' AND content_sha256 ~ '^[0-9a-f]{64}$' "
            "AND structural_path <> ''",
            name="ck_change_atlas_evidence_block_identity",
        ),
        CheckConstraint(
            "normalized_text <> '' AND source_start >= 0 AND source_end > source_start "
            "AND jsonb_typeof(source_mapping) = 'object' AND source_mapping <> '{}'::jsonb",
            name="ck_change_atlas_evidence_block_mapping",
        ),
        UniqueConstraint(
            "normalized_document_id",
            "structural_path",
            name="uq_change_atlas_evidence_block_path",
        ),
        UniqueConstraint(
            "id", "structural_id", name="uq_change_atlas_evidence_block_id_structural"
        ),
        Index(
            "ix_change_atlas_evidence_blocks_structural",
            "structural_id",
            "content_sha256",
        ),
    )


class ChangeAtlasExtractionWork(Base):
    __tablename__ = "change_atlas_extraction_work"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_key: Mapped[str] = mapped_column(String(64), nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    source_run_key: Mapped[str] = mapped_column(String, nullable=False)
    evidence_block_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    evidence_structural_id: Mapped[str] = mapped_column(String(64), nullable=False)
    document_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_identity: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    context_before: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    context_after: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    state: Mapped[str] = mapped_column(String, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deferred_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    attempts: Mapped[list[ChangeAtlasExtractionAttempt]] = relationship(back_populates="work")

    __table_args__ = (
        ForeignKeyConstraint(
            ["evidence_block_id", "evidence_structural_id"],
            ["change_atlas_evidence_blocks.id", "change_atlas_evidence_blocks.structural_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_extraction_work_evidence",
        ),
        CheckConstraint(
            "work_key ~ '^[0-9a-f]{64}$' AND source_id <> '' AND source_run_key <> '' "
            "AND document_revision_sha256 ~ '^[0-9a-f]{64}$' "
            "AND jsonb_typeof(contract_identity) = 'object' AND contract_identity <> '{}'::jsonb "
            "AND jsonb_typeof(context_before) = 'array' "
            "AND jsonb_typeof(context_after) = 'array'",
            name="ck_change_atlas_extraction_work_identity",
        ),
        CheckConstraint(
            "state IN ('queued','running','provider_succeeded','needs_review',"
            "'validation_failed','provider_failed','budget_deferred')",
            name="ck_change_atlas_extraction_work_state",
        ),
        CheckConstraint(
            "(state = 'running' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR "
            "(state <> 'running' AND lease_owner IS NULL AND lease_expires_at IS NULL)",
            name="ck_change_atlas_extraction_work_lease",
        ),
        CheckConstraint(
            "(state = 'budget_deferred' AND deferred_reason IS NOT NULL) OR "
            "(state <> 'budget_deferred' AND deferred_reason IS NULL)",
            name="ck_change_atlas_extraction_work_deferral",
        ),
        UniqueConstraint("work_key", name="uq_change_atlas_extraction_work_key"),
        Index("ix_change_atlas_extraction_work_state", "state", "lease_expires_at"),
        Index(
            "ix_change_atlas_extraction_work_source",
            "source_id",
            "created_at",
        ),
    )


class ChangeAtlasExtractionBudgetReservation(Base):
    __tablename__ = "change_atlas_extraction_budget_reservations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    invocation_kind: Mapped[str] = mapped_column(String, nullable=False)
    estimated_input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_cost_sgd: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    actual_input_tokens: Mapped[int | None] = mapped_column(Integer)
    actual_cost_sgd: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    state: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "invocation_kind IN ('extract','repair') AND estimated_input_tokens >= 0 AND "
            "(estimated_cost_sgd IS NULL OR estimated_cost_sgd >= 0) AND "
            "(actual_input_tokens IS NULL OR actual_input_tokens >= 0) AND "
            "(actual_cost_sgd IS NULL OR actual_cost_sgd >= 0) AND "
            "state IN ('reserved','reconciled')",
            name="ck_change_atlas_extraction_budget_reservation",
        ),
        Index(
            "ix_change_atlas_extraction_budget_reservations_work",
            "work_id",
            "created_at",
        ),
    )


class ChangeAtlasExtractionReuse(Base):
    """Immutable lineage recording a work-key reuse by another document revision."""

    __tablename__ = "change_atlas_extraction_reuse"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    document_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "document_revision_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_extraction_reuse_revision",
        ),
        UniqueConstraint(
            "work_id",
            "document_revision_sha256",
            name="uq_change_atlas_extraction_reuse_revision",
        ),
        Index("ix_change_atlas_extraction_reuse_work", "work_id", "created_at"),
    )


class ChangeAtlasExtractionAttempt(Base):
    __tablename__ = "change_atlas_extraction_attempts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    work_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    budget_reservation_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "change_atlas_extraction_budget_reservations.id", ondelete="RESTRICT"
        ),
        nullable=False,
        unique=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    invocation_kind: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[str] = mapped_column(String, nullable=False)
    resolved_provider: Mapped[str] = mapped_column(String, nullable=False)
    resolved_model: Mapped[str] = mapped_column(String, nullable=False)
    raw_response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_code: Mapped[str | None] = mapped_column(String)
    error_message: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    call_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    currency: Mapped[str | None] = mapped_column(String(3))
    pricing_version: Mapped[str | None] = mapped_column(String)
    pricing_provenance: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    repair_of_attempt_id: Mapped[int | None] = mapped_column(
        BigInteger,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    work: Mapped[ChangeAtlasExtractionWork] = relationship(back_populates="attempts")

    __table_args__ = (
        CheckConstraint(
            "attempt_number > 0 AND invocation_kind IN ('extract','repair') AND "
            "resolved_provider <> '' AND resolved_model <> '' AND "
            "state IN ('provider_succeeded','provider_failed','schema_failed')",
            name="ck_change_atlas_extraction_attempt_state",
        ),
        CheckConstraint(
            "(input_tokens IS NULL OR input_tokens >= 0) AND "
            "(output_tokens IS NULL OR output_tokens >= 0) AND "
            "((call_cost IS NULL AND currency IS NULL AND pricing_version IS NULL) OR "
            "(call_cost >= 0 AND currency ~ '^[A-Z]{3}$' AND pricing_version <> '')) AND "
            "jsonb_typeof(pricing_provenance) = 'object'",
            name="ck_change_atlas_extraction_attempt_usage",
        ),
        CheckConstraint(
            "((invocation_kind = 'extract' AND repair_of_attempt_id IS NULL) OR "
            "(invocation_kind = 'repair' AND repair_of_attempt_id IS NOT NULL)) AND "
            "(repair_of_attempt_id IS NULL OR repair_of_attempt_id <> id)",
            name="ck_change_atlas_extraction_attempt_repair",
        ),
        ForeignKeyConstraint(
            ["repair_of_attempt_id", "work_id"],
            [
                "change_atlas_extraction_attempts.id",
                "change_atlas_extraction_attempts.work_id",
            ],
            ondelete="RESTRICT",
            name="fk_change_atlas_extraction_attempt_repair_work",
        ),
        CheckConstraint(
            "(state = 'provider_succeeded' AND raw_response IS NOT NULL AND error_message IS NULL) "
            "OR (state <> 'provider_succeeded' AND error_message IS NOT NULL)",
            name="ck_change_atlas_extraction_attempt_result",
        ),
        UniqueConstraint(
            "work_id",
            "attempt_number",
            name="uq_change_atlas_extraction_attempt_number",
        ),
        UniqueConstraint(
            "id", "work_id", name="uq_change_atlas_extraction_attempt_id_work"
        ),
        Index("ix_change_atlas_extraction_attempts_work", "work_id", "attempt_number"),
    )


class ChangeAtlasProposedClaim(Base):
    __tablename__ = "change_atlas_proposed_claims"

    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    work_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_extraction_work.id", ondelete="RESTRICT"),
        nullable=False,
    )
    attempt_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    claim_type: Mapped[str] = mapped_column(String, nullable=False)
    proposed_value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    semantic_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    review_state: Mapped[str] = mapped_column(String, nullable=False)
    validation_outcomes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    contradiction_claim_id: Mapped[str | None] = mapped_column(String(64))
    duplicate_of_claim_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "work_id"],
            ["change_atlas_extraction_attempts.id", "change_atlas_extraction_attempts.work_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_attempt_work",
        ),
        ForeignKeyConstraint(
            ["contradiction_claim_id"],
            ["change_atlas_proposed_claims.claim_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_contradiction",
        ),
        ForeignKeyConstraint(
            ["duplicate_of_claim_id"],
            ["change_atlas_proposed_claims.claim_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_duplicate",
        ),
        CheckConstraint(
            "claim_id ~ '^[0-9a-f]{64}$' AND semantic_fingerprint ~ '^[0-9a-f]{64}$' "
            "AND claim_type <> '' AND jsonb_typeof(proposed_value) = 'object'",
            name="ck_change_atlas_proposed_claim_identity",
        ),
        CheckConstraint(
            "review_state IN "
            "('validation_failed','needs_review','approved','rejected','superseded')",
            name="ck_change_atlas_proposed_claim_review_state",
        ),
        CheckConstraint(
            "jsonb_typeof(validation_outcomes) = 'object'",
            name="ck_change_atlas_proposed_claim_validation",
        ),
        CheckConstraint(
            "contradiction_claim_id IS NULL OR contradiction_claim_id <> claim_id",
            name="ck_change_atlas_proposed_claim_contradiction",
        ),
        CheckConstraint(
            "duplicate_of_claim_id IS NULL OR duplicate_of_claim_id <> claim_id",
            name="ck_change_atlas_proposed_claim_duplicate",
        ),
        Index(
            "ix_change_atlas_proposed_claims_review",
            "review_state",
            "created_at",
        ),
        Index(
            "ix_change_atlas_proposed_claims_semantic",
            "semantic_fingerprint",
            "review_state",
        ),
    )


class ChangeAtlasProposedClaimEvidence(Base):
    __tablename__ = "change_atlas_proposed_claim_evidence"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
        nullable=False,
    )
    evidence_block_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    evidence_structural_id: Mapped[str] = mapped_column(String(64), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    exact_quote: Mapped[str] = mapped_column(Text, nullable=False)
    quote_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["evidence_block_id", "evidence_structural_id"],
            ["change_atlas_evidence_blocks.id", "change_atlas_evidence_blocks.structural_id"],
            ondelete="RESTRICT",
            name="fk_change_atlas_proposed_claim_evidence_block",
        ),
        CheckConstraint(
            "start_offset >= 0 AND end_offset > start_offset",
            name="ck_change_atlas_proposed_claim_evidence_offsets",
        ),
        CheckConstraint(
            "exact_quote <> '' AND quote_sha256 ~ '^[0-9a-f]{64}$' AND "
            "jsonb_typeof(source_mapping) = 'object' AND source_mapping <> '{}'::jsonb",
            name="ck_change_atlas_proposed_claim_evidence_quote",
        ),
        UniqueConstraint(
            "claim_id",
            "evidence_block_id",
            "start_offset",
            "end_offset",
            name="uq_change_atlas_proposed_claim_evidence_span",
        ),
        Index(
            "ix_change_atlas_proposed_claim_evidence_claim",
            "claim_id",
            "evidence_block_id",
        ),
    )


class ChangeAtlasReviewDecision(Base):
    __tablename__ = "change_atlas_review_decisions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    claim_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String, nullable=False)
    original_value: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    decided_value: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True)
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' "
            "AND reviewer_role <> '' AND reason <> ''",
            name="ck_change_atlas_review_decision_identity",
        ),
        CheckConstraint(
            "jsonb_typeof(original_value) = 'object' AND "
            "((decision = 'approved' AND decided_value IS NOT NULL) OR "
            "(decision = 'rejected' AND decided_value IS NULL))",
            name="ck_change_atlas_review_decision_value",
        ),
        UniqueConstraint("claim_id", name="uq_change_atlas_review_decision_claim"),
        Index(
            "ix_change_atlas_review_decisions_reviewer",
            "reviewer_id",
            "decided_at",
        ),
    )


class ChangeAtlasClaimRelationProposal(Base):
    """Immutable human-reviewed duplicate, contradiction, or retraction proposal."""

    __tablename__ = "change_atlas_claim_relation_proposals"

    proposal_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    proposal_kind: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False)
    source_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    prior_source_revision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    proposed_claim_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
    )
    target_claim_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("change_atlas_proposed_claims.claim_id", ondelete="RESTRICT"),
        nullable=False,
    )
    removed_claim_evidence_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("change_atlas_proposed_claim_evidence.id", ondelete="RESTRICT"),
    )
    state: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        CheckConstraint(
            "proposal_id ~ '^[0-9a-f]{64}$' AND source_id <> '' AND "
            "source_revision_sha256 ~ '^[0-9a-f]{64}$' AND "
            "prior_source_revision_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_change_atlas_claim_relation_proposal_identity",
        ),
        CheckConstraint(
            "proposal_kind IN ('duplicate','contradiction','retraction')",
            name="ck_change_atlas_claim_relation_proposal_kind",
        ),
        CheckConstraint(
            "state IN ('needs_review','approved','rejected')",
            name="ck_change_atlas_claim_relation_proposal_state",
        ),
        CheckConstraint(
            "((proposal_kind IN ('duplicate','contradiction') AND "
            "proposed_claim_id IS NOT NULL AND removed_claim_evidence_id IS NULL) OR "
            "(proposal_kind = 'retraction' AND proposed_claim_id IS NULL AND "
            "removed_claim_evidence_id IS NOT NULL))",
            name="ck_change_atlas_claim_relation_proposal_shape",
        ),
        CheckConstraint(
            "proposed_claim_id IS NULL OR proposed_claim_id <> target_claim_id",
            name="ck_change_atlas_claim_relation_proposal_distinct_claims",
        ),
        Index(
            "ix_change_atlas_claim_relation_proposals_review",
            "state",
            "created_at",
        ),
        Index(
            "ix_change_atlas_claim_relation_proposals_revision",
            "source_id",
            "source_revision_sha256",
        ),
    )


class ChangeAtlasClaimRelationReviewDecision(Base):
    """Immutable human decision for a claim-relation proposal."""

    __tablename__ = "change_atlas_claim_relation_review_decisions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    proposal_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("change_atlas_claim_relation_proposals.proposal_id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String, nullable=False)
    reviewer_role: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved','rejected') AND reviewer_id <> '' AND "
            "reviewer_role <> '' AND reason <> ''",
            name="ck_change_atlas_claim_relation_review_identity",
        ),
        UniqueConstraint(
            "proposal_id", name="uq_change_atlas_claim_relation_review_proposal"
        ),
        Index(
            "ix_change_atlas_claim_relation_reviews_reviewer",
            "reviewer_id",
            "decided_at",
        ),
    )
