## ADDED Requirements

### Requirement: Public Research Persistence Boundary
The anonymous public map SHALL persist only Sale/Rent context, place, published research filters, priorities, comparison, display preferences, and saved views in browser-local storage; listing filters, listing-search state, and server persistence SHALL be excluded.
ID: REQ-map-view-state-persistence-007
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public research state changes
- **WHEN** an anonymous visitor changes supported map or research context
- **THEN** the browser stores the state locally without listing fields or backend writes

#### Scenario: Local state cannot be restored
- **WHEN** stored state is absent, invalid, unavailable, or from an unsupported schema version
- **THEN** the public map uses explicit research defaults without silently falling back to server persistence
