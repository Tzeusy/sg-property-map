## ADDED Requirements

### Requirement: Transaction Evidence Audience Boundary
Official Sale/Rent transaction ingestion, canonical resolution, filtering, spatial queries, and aggregation SHALL provide the primary public price evidence; listing benchmark fallback, deal scoring, and listing-oriented reports SHALL remain private when retained.
ID: REQ-transaction-data-018
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public transaction evidence is published
- **WHEN** Sale or Rent evidence is exported for anonymous research
- **THEN** it derives from canonical transaction/property records with period and provenance metadata rather than live listing fallback

#### Scenario: Retained private listing integration runs
- **WHEN** a private workflow compares a listing with transaction benchmarks
- **THEN** that integration remains outside anonymous public interpretation and vocabulary
