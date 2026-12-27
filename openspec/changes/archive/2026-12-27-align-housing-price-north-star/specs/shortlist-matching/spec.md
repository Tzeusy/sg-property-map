## ADDED Requirements

### Requirement: Canonical Resolution Without Public Shortlist Semantics
Canonical naming, fingerprinting, deduplication, catalog seeding, and property resolution MAY support public evidence, but requirement-driven shortlist matching and listing constraints SHALL remain private when retained and SHALL NOT define public comparison.
ID: REQ-shortlist-matching-010
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public property identity is resolved
- **WHEN** a public transaction or comparison references a property
- **THEN** canonical identity may be used without exposing shortlist, requirement, or listing-match semantics

#### Scenario: Retained private matching runs
- **WHEN** a private workflow filters listings against a requirement
- **THEN** the result remains outside anonymous public state, copy, and feature availability
