# Property Map Agent Interface

## Purpose

Defines the read-only browser state report, settling semantics, offline journey probe command, synthetic city fixture, and accessible control naming contract for automated map verification.

## Requirements

### Requirement: The application reports what it shows
Every build SHALL expose a versioned, read-only report containing the current state, active revision, readiness, homes drawn with their value and colour class, selection, visible messages and work counts.

ID: REQ-property-map-agent-interface-001
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Read drawn homes
- **WHEN** an agent asks for the homes drawn in the current view
- **THEN** the report comes from what the map has rendered, not from the data it was asked to render

#### Scenario: Read-only
- **WHEN** a caller changes a returned report
- **THEN** the application is unaffected
- **AND** the report offers no action that a visitor could not perform through the page or its address

#### Scenario: No private data
- **WHEN** a report is produced
- **THEN** saved places appear only as a count

### Requirement: Settling is observable
The report SHALL distinguish working, settled, degraded and failed, and MUST declare settled only when the panel and map both reflect the latest state.

ID: REQ-property-map-agent-interface-002
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Wait without sleeping
- **WHEN** an agent performs an action and waits for it to settle
- **THEN** the wait ends once the latest action is displayed, without a fixed delay

#### Scenario: Degraded result
- **WHEN** an optional resource has failed
- **THEN** the report says degraded and names the resource, matching the message shown to the visitor

### Requirement: One command verifies a journey
The repository SHALL provide a probe command that starts the built application, opens an address, performs named actions, and writes a structured result with a screenshot.

ID: REQ-property-map-agent-interface-003
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why
Scope: v1-mandatory

#### Scenario: Successful probe
- **WHEN** an agent runs a journey whose expectations hold
- **THEN** the command exits successfully with the report, screenshot path and any browser errors

#### Scenario: Failed probe
- **WHEN** an expectation fails, the page reports an error, or settling exceeds its limit
- **THEN** the command exits unsuccessfully and names the step, expected value and actual value

#### Scenario: Parallel probes
- **WHEN** several probes run at once on one machine
- **THEN** none shares a port, profile or output path with another

### Requirement: Tests use a small known city
The repository SHALL include a synthetic dataset, valid under the published contracts, that covers every home class, thin and missing evidence, flat types, unmatched buildings, an unusual name and out-of-date data.

ID: REQ-property-map-agent-interface-004
Source: about/craft-and-care/testing-and-verification.md #Testing and Verification; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Offline
- **WHEN** the tests and probe run without network, database or credentials
- **THEN** they produce the same results as with them

#### Scenario: Contract drift
- **WHEN** a contract changes without the synthetic dataset
- **THEN** the gate fails

### Requirement: Controls have stable names
Every interactive control SHALL have a unique accessible role and name within its region, and tests MUST locate controls by them.

ID: REQ-property-map-agent-interface-005
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6; REQ-property-map-explorer-015
Scope: v1-mandatory

#### Scenario: Ambiguous control
- **WHEN** two controls in one region share a role and name
- **THEN** the gate fails and names them

## Source References

- `openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md`
- `about/craft-and-care/testing-and-verification.md`
