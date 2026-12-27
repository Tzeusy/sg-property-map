# Local-First Quality Gates

- Status: Adopted
- Date: 2026-07-19
- Governing contract: RFC 0005, Modular Boundaries and Change Safety

## Decision

The repository-owned `scripts/run_local_quality_gates.py` command and its
successful exact-head JSON report are the authoritative quality-gate evidence
for merging. GitHub Actions is manual, self-hosted, and advisory only. GitHub
queue, capacity, billing, pending, skipped, or failed state is never itself a
merge blocker.

This decision changes the execution and evidence carrier, not RFC 0005's
risk-scaled gate contents. Human exact-head review and approval remain separate
requirements and cannot be inferred from a green local report.

## Rationale

The repository is private and does not have unlimited hosted Actions minutes.
Making hosted capacity part of the merge path couples source delivery to an
account-level quota that says nothing about source correctness. Agents already
work on the trusted local machine, where the same commands can run against the
exact committed head with PostgreSQL, browser, and build dependencies available.

One local runner also prevents drift between an agent checklist and a second
Actions-only command graph. The optional workflow delegates to that runner and
therefore remains useful for diagnostics without becoming a second authority.

## Consequences

- Candidate heads must be committed and clean before authoritative verification.
- Reports record base, merge-base, exact head, selection rationale, command
  results, and final repository state without environment values.
- Mandatory gates cannot be skipped; explicit options only widen selection.
- Coordinators block on missing, stale, or failed local evidence, not Actions
  capacity, billing, queue, or check state.
- Reviewers compare the report head with the current PR head before accepting it.

Operational usage is documented in `docs/CI_QUALITY_GATES.md`.
