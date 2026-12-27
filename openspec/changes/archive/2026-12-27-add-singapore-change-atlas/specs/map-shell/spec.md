## ADDED Requirements

### Requirement: Future Context Research Lens Composition
The map shell SHALL compose Future context as a capability-gated research lens that visually suspends price, PSF, or priority heatmaps while preserving their state and SHALL NOT treat planning evidence as another heatmap metric.

ID: REQ-map-shell-018
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 10 and 11
Scope: v1-mandatory

#### Scenario: Future context opens over an active heatmap
- **WHEN** a visitor activates Future context while a supported heatmap is visible
- **THEN** the shell hides that heatmap and renders only Atlas geometry plus its evidence legend
- **AND** preserves the prior mode and filters for restoration

#### Scenario: Future context closes
- **WHEN** the visitor returns to price or priority evidence
- **THEN** the shell removes Atlas geometry and restores the previous supported heatmap state
- **AND** does not combine future planning geometry into a price-coloured layer
