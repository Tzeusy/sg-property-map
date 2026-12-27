## ADDED Requirements

### Requirement: Public Evidence Collection Boundary
Public housing research SHALL consume verified transaction, canonical-property, geodata, and provenance outputs from source-safe ingestion and SHALL NOT expose or depend on live portal results; portal listing acquisition MAY remain private/operator behavior.
ID: REQ-data-collection-024
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public artifacts are exported
- **WHEN** collected data is selected for anonymous public publication
- **THEN** only verified durable evidence is exported and no live portal listing result is published

#### Scenario: Retained portal collection runs
- **WHEN** an operator executes a portal collector
- **THEN** rate limits, retries, caching, cooldowns, attribution, and provenance remain enforced outside the public interaction contract
