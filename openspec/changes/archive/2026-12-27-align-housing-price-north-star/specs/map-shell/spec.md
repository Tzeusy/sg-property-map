## ADDED Requirements

### Requirement: Public Property-Evidence Map Boundary
The anonymous public map SHALL center canonical property, Sale/Rent transaction, place, priority, comparison, and provenance evidence and SHALL NOT expose live listing markers, listing actions, listing detail, or marketplace search exits.
ID: REQ-map-shell-017
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Visitor opens property evidence
- **WHEN** an anonymous visitor focuses a canonical property
- **THEN** the map offers transaction history, comparison, place context, and provenance without a listing or marketplace action

#### Scenario: Public evidence is missing
- **WHEN** the selected property or place lacks evidence for the active Sale/Rent context
- **THEN** the map shows an explicit no-evidence state without substituting live listings
