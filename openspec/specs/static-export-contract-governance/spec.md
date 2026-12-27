# Static Export Contract Governance

## Purpose

Defines versioned backend schema-contract governance and manifest contract metadata for static-public export datasets.

## Requirements

### Requirement: Versioned static export contracts
The system SHALL define backend-owned, versioned contracts for every static-public dataset emitted by the export pipeline.

ID: REQ-static-export-contract-governance-001
Source: [Observed] f1b975a:openspec/specs/static-export-contract-governance/spec.md#Versioned static export contracts
Scope: v1-mandatory

#### Scenario: Export contract validation succeeds before publish
- **WHEN** the export pipeline generates static datasets
- **THEN** each dataset payload MUST validate against its declared contract schema version
- **AND** publication MUST fail if any dataset violates the declared schema

#### Scenario: Breaking contract updates are explicit
- **WHEN** a contract change removes fields, changes field semantics, or changes required-field status incompatibly
- **THEN** the contract version MUST be incremented according to the contract versioning policy
- **AND** the manifest MUST record the updated contract version for all affected datasets

### Requirement: Contract metadata is published per dataset
The system SHALL publish contract metadata that allows deterministic compatibility checks by consumers.

ID: REQ-static-export-contract-governance-002
Source: [Observed] f1b975a:openspec/specs/static-export-contract-governance/spec.md#Contract metadata is published per dataset
Scope: v1-mandatory

#### Scenario: Dataset contract metadata is discoverable
- **WHEN** a consumer loads `manifest.json`
- **THEN** each dataset entry MUST include contract identifier and contract version metadata
- **AND** metadata MUST be sufficient to resolve the expected schema without inspecting payload content

#### Scenario: Mixed-version dataset sets are explicit
- **WHEN** a publication revision contains datasets on different contract versions
- **THEN** the manifest MUST expose each dataset's contract version independently
- **AND** consumers MUST NOT infer a single global contract version for all datasets
