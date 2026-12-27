## ADDED Requirements

### Requirement: Public PSF Evidence Boundary
The public product SHALL present PSF as sourced Sale/Rent transaction evidence or explicitly derived interpretation and SHALL NOT expose requirement-scoped listing benchmarks, deal grades, or listing price-drop semantics.
ID: REQ-psf-scoring-010
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public visitor inspects PSF
- **WHEN** a public surface displays a PSF value or aggregate
- **THEN** it identifies the transaction context, applicable period, derivation basis, and known limitations without a deal label

#### Scenario: Retained private listing score is computed
- **WHEN** a private/operator workflow computes a listing benchmark or grade
- **THEN** it remains outside anonymous public metrics, alerts, and copy
