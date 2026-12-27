## ADDED Requirements

### Requirement: Public Research State Sharing Boundary
Public share URLs and exported/imported view state SHALL encode Sale/Rent context, place, published research filters, priorities, comparison, and display state without listing filters, listing-search state, server profiles, or private identifiers.
ID: REQ-map-view-sharing-008
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Visitor shares public research
- **WHEN** an anonymous visitor creates a share URL or exports view state
- **THEN** the serialized payload contains only portable public research context and no listing or private-user state

#### Scenario: Visitor imports public research
- **WHEN** an anonymous visitor opens a shared URL or imports a saved view
- **THEN** the browser restores supported research context without requesting a backend profile
