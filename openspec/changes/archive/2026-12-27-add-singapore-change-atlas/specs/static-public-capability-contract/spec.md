## ADDED Requirements

### Requirement: Future Context Capability and Artifact Dependencies
The static manifest SHALL publish a `future_context` capability whose supported state requires compatible event-index, bounded-geometry, provenance, and planning-horizon contracts in the same active revision.

ID: REQ-static-public-capability-contract-004
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 9 and 11
Scope: v1-mandatory

#### Scenario: Complete compatible Atlas revision is active
- **WHEN** all required Future-context contracts pass schema, integrity, parity, and performance verification
- **THEN** the manifest may declare `future_context` supported with contract/revision metadata
- **AND** the frontend may request only those declared artifacts

#### Scenario: Required Atlas dependency is missing or invalid
- **WHEN** any required index, geometry, provenance, horizon, or contract version is absent or incompatible
- **THEN** `future_context` resolves unsupported with a machine-readable reason
- **AND** no partial artifact set is presented as complete evidence
