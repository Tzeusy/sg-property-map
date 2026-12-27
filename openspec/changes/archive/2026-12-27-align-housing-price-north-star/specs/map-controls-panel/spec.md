## ADDED Requirements

### Requirement: Public Research Controls Boundary
The anonymous public controls SHALL use Sale/Rent transaction context and research filters over published price, PSF, accessibility, and place evidence; they SHALL NOT expose live listing filters, listing counts, or listing-search actions.
ID: REQ-map-controls-panel-012
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public controls render
- **WHEN** an anonymous visitor opens map controls
- **THEN** available controls operate on published research evidence without listing inventory or backend-dependent filters

#### Scenario: Public filter is unsupported
- **WHEN** a research filter is unsupported by the active static capability contract
- **THEN** the control is absent or explicitly unavailable without falling back to a listing or private API query
