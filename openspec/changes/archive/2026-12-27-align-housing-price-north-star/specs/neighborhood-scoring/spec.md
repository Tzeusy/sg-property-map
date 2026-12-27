## ADDED Requirements

### Requirement: Property and Place Context Boundary
Amenity and accessibility signals used by the public product SHALL be anchored to canonical properties or places and SHALL support browser-local priority match without requiring a live listing or server-owned persona.
ID: REQ-neighborhood-scoring-006
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public place context is evaluated
- **WHEN** an anonymous visitor focuses a property or place
- **THEN** available amenity and accessibility evidence is evaluated independently of live listing inventory

#### Scenario: Public priority weights are applied
- **WHEN** an anonymous visitor changes place-related weights
- **THEN** match context updates locally from published signals and exposes unavailable dimensions explicitly
