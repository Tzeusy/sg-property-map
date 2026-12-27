## ADDED Requirements

### Requirement: Requirement Matching Audience Boundary
Cross-user requirements, requirement-listing matching, synchronization, and server-owned requirement lifecycle SHALL remain private/operator behavior when retained; anonymous public priority match SHALL use browser-local inputs and published evidence.
ID: REQ-search-requirements-006
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public visitor changes a priority
- **WHEN** an anonymous visitor changes a priority, weight, or preset
- **THEN** match context updates locally without creating, querying, or synchronizing a server requirement

#### Scenario: Retained private requirement workflow runs
- **WHEN** a private/operator workflow matches listings to a requirement
- **THEN** it remains outside the anonymous public product contract
