## ADDED Requirements

### Requirement: Future Context Controlled Browser and Parity Journey
Static-public release verification SHALL run Future context through the adopted production-build profiles and cold, warm-same-revision, revision-change, degraded-fallback, and offline-revisit lifecycle states, verifying event-index/chunk selection, horizon semantics, provenance, capability gating, state restoration, and absence of live API or price-inference behavior.

ID: REQ-static-public-parity-gates-007
Source: openspec/changes/define-public-map-performance-budgets/design.md #Decisions; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Full Atlas browser matrix passes
- **WHEN** a candidate revision declares Future context supported
- **THEN** every adopted profile and lifecycle state produces correct source-backed geometry, facts, horizon, state restoration, and failure behavior within signed budgets
- **AND** reports include requested/used chunk keys, encoded/identity bytes, cache source, render counts, memory/storage, revision, capability, and git/browser/container identity

#### Scenario: Atlas static/API parity or prohibition fails
- **WHEN** exported Atlas facts differ from canonical accepted versions, an unsupported artifact is requested, a live API is called, or the UI emits future-price/uplift semantics
- **THEN** release verification fails before revision activation
- **AND** retains the conflicting canonical record, artifact, request, or rendered evidence for diagnosis
