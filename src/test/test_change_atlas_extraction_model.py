from __future__ import annotations

from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import JSONB

from main.models.change_atlas_extraction import (
    ChangeAtlasClaimRelationProposal,
    ChangeAtlasClaimRelationReviewDecision,
    ChangeAtlasEvidenceBlock,
    ChangeAtlasExtractionAttempt,
    ChangeAtlasExtractionBudgetReservation,
    ChangeAtlasExtractionReuse,
    ChangeAtlasExtractionWork,
    ChangeAtlasNormalizedDocument,
    ChangeAtlasProposedClaim,
    ChangeAtlasProposedClaimEvidence,
    ChangeAtlasReviewDecision,
)


def test_extraction_tables_preserve_durable_work_attempt_claim_and_review_lineage() -> None:
    assert ChangeAtlasNormalizedDocument.__tablename__ == "change_atlas_normalized_documents"
    assert ChangeAtlasEvidenceBlock.__tablename__ == "change_atlas_evidence_blocks"
    assert ChangeAtlasExtractionWork.__tablename__ == "change_atlas_extraction_work"
    assert ChangeAtlasExtractionBudgetReservation.__tablename__ == (
        "change_atlas_extraction_budget_reservations"
    )
    assert ChangeAtlasExtractionReuse.__tablename__ == "change_atlas_extraction_reuse"
    assert ChangeAtlasExtractionAttempt.__tablename__ == "change_atlas_extraction_attempts"
    assert ChangeAtlasProposedClaim.__tablename__ == "change_atlas_proposed_claims"
    assert ChangeAtlasProposedClaimEvidence.__tablename__ == (
        "change_atlas_proposed_claim_evidence"
    )
    assert ChangeAtlasReviewDecision.__tablename__ == "change_atlas_review_decisions"
    assert ChangeAtlasClaimRelationProposal.__tablename__ == (
        "change_atlas_claim_relation_proposals"
    )
    assert ChangeAtlasClaimRelationReviewDecision.__tablename__ == (
        "change_atlas_claim_relation_review_decisions"
    )

    assert {
        "source_release_id",
        "normalizer_version",
        "normalized_sha256",
        "status",
        "diagnostic",
    } <= set(ChangeAtlasNormalizedDocument.__table__.c.keys())
    assert {
        "work_key",
        "source_run_key",
        "document_revision_sha256",
        "contract_identity",
        "context_before",
        "context_after",
        "state",
        "lease_owner",
        "lease_expires_at",
        "deferred_reason",
    } <= set(ChangeAtlasExtractionWork.__table__.c.keys())
    assert {
        "invocation_kind",
        "budget_reservation_id",
        "resolved_provider",
        "resolved_model",
        "raw_response",
        "input_tokens",
        "output_tokens",
        "call_cost",
        "currency",
        "pricing_version",
        "pricing_provenance",
        "repair_of_attempt_id",
    } <= set(ChangeAtlasExtractionAttempt.__table__.c.keys())
    assert isinstance(ChangeAtlasExtractionWork.__table__.c.contract_identity.type, JSONB)
    assert isinstance(ChangeAtlasExtractionAttempt.__table__.c.raw_response.type, JSONB)
    assert ChangeAtlasExtractionAttempt.__table__.c.input_tokens.nullable
    assert ChangeAtlasExtractionAttempt.__table__.c.output_tokens.nullable


def test_extraction_tables_have_identity_lease_review_and_lineage_constraints() -> None:
    work = inspect(ChangeAtlasExtractionWork).local_table
    attempts = inspect(ChangeAtlasExtractionAttempt).local_table
    claims = inspect(ChangeAtlasProposedClaim).local_table
    evidence = inspect(ChangeAtlasProposedClaimEvidence).local_table
    decisions = inspect(ChangeAtlasReviewDecision).local_table
    relation_proposals = inspect(ChangeAtlasClaimRelationProposal).local_table
    relation_decisions = inspect(ChangeAtlasClaimRelationReviewDecision).local_table

    assert {constraint.name for constraint in work.constraints} >= {
        "uq_change_atlas_extraction_work_key",
        "ck_change_atlas_extraction_work_state",
        "ck_change_atlas_extraction_work_lease",
    }
    assert {constraint.name for constraint in attempts.constraints} >= {
        "uq_change_atlas_extraction_attempt_number",
        "ck_change_atlas_extraction_attempt_usage",
        "ck_change_atlas_extraction_attempt_repair",
        "fk_change_atlas_extraction_attempt_repair_work",
    }
    assert {constraint.name for constraint in claims.constraints} >= {
        "ck_change_atlas_proposed_claim_review_state"
    }
    assert {constraint.name for constraint in evidence.constraints} >= {
        "ck_change_atlas_proposed_claim_evidence_offsets",
        "ck_change_atlas_proposed_claim_evidence_quote",
    }
    assert {constraint.name for constraint in decisions.constraints} >= {
        "uq_change_atlas_review_decision_claim",
        "ck_change_atlas_review_decision_value",
    }
    assert {constraint.name for constraint in relation_proposals.constraints} >= {
        "ck_change_atlas_claim_relation_proposal_kind",
        "ck_change_atlas_claim_relation_proposal_shape",
        "ck_change_atlas_claim_relation_proposal_state",
    }
    assert {constraint.name for constraint in relation_decisions.constraints} >= {
        "ck_change_atlas_claim_relation_review_identity",
        "uq_change_atlas_claim_relation_review_proposal",
    }
