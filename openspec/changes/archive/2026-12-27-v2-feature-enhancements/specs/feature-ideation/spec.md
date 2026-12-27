## MODIFIED Requirements

### Requirement: V2 candidate backlog
The project SHALL preserve the V2 candidate catalog as non-normative historical research and SHALL NOT treat its rankings, implementation waves, or architecture sketches as backlog priority or implementation authorization.

ID: REQ-feature-ideation-001
Source: openspec/changes/v2-feature-enhancements/proposal.md #Status and Authority
Scope: v1-mandatory

#### Scenario: Candidate research remains non-committal
- **WHEN** the `v2-feature-enhancements` change is validated
- **THEN** its candidate research remains explicitly non-normative outside the delta-spec parser path
- **AND** the proposal classifies every candidate as retain, reframe, or reject
- **AND** no classification by itself commits a candidate to implementation
- **AND** historical rankings, waves, and architecture sketches do not establish backlog priority

## ADDED Requirements

### Requirement: Ideation-stage V2 candidate promotion gate
The project SHALL treat this package as non-normative research and SHALL NOT implement or accept a candidate until a dedicated, doctrine-compatible OpenSpec change is reviewed and receives recorded human owner sign-off.

ID: REQ-feature-ideation-002
Source: openspec/changes/v2-feature-enhancements/proposal.md #Status and Authority
Scope: v1-mandatory

#### Scenario: Candidate research remains non-committal
- **WHEN** the `v2-feature-enhancements` change is validated
- **THEN** its candidate research remains explicitly non-normative outside the delta-spec parser path
- **AND** the proposal classifies every candidate as retain, reframe, or reject
- **AND** no classification by itself commits a candidate to implementation

#### Scenario: Candidate promotion requires owner approval
- **WHEN** a V2 candidate is selected for delivery
- **THEN** it is captured in a dedicated OpenSpec change with current evidence, concrete requirements, tasks, and verification scope
- **AND** that change demonstrates compatibility with the adopted housing-price doctrine
- **AND** implementation waits until human owner sign-off is recorded on that dedicated change
- **AND** the original research notes remain available as supporting context
