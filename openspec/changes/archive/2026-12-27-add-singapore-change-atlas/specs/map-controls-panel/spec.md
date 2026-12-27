## ADDED Requirements

### Requirement: Capability-Gated Future Context Controls
The control surface SHALL expose Future context separately from Heatmaps and SHALL provide only supported planning horizon, category, lifecycle, commitment, and spatial-scope controls supplied by the active Atlas contract.

ID: REQ-map-controls-panel-013
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 10 and 11
Scope: v1-mandatory

#### Scenario: Future context is supported
- **WHEN** the active capability contract supports Future context
- **THEN** the panel exposes the lens and its evidence filters with evidence-as-of separate from planning horizon
- **AND** no control promises price impact, uplift, valuation, or investment potential

#### Scenario: A filter dimension is unsupported
- **WHEN** an active Atlas contract does not support a category, horizon, lifecycle, or spatial-scope dimension
- **THEN** that control is omitted or explicitly unavailable according to capability metadata
- **AND** the client does not fabricate a local approximation
