## ADDED Requirements

### Requirement: Public Research Toolbar Boundary
The anonymous public toolbar SHALL expose Sale/Rent evidence context and entry points for search, comparison, saved research, provenance, and display preferences while omitting listing favorites, profile, ingestion, and administration actions.
ID: REQ-top-right-toolbar-015
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public toolbar renders
- **WHEN** the toolbar renders in anonymous public mode
- **THEN** its labels and actions use Sale/Rent research vocabulary and omit listing or backend-dependent controls

#### Scenario: Private toolbar renders
- **WHEN** the toolbar renders in an authenticated private/operator mode
- **THEN** retained private actions remain runtime-gated and do not alter the anonymous toolbar contract
