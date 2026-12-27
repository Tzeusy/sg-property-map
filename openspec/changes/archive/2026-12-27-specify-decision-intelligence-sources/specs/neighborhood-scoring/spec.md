## ADDED Requirements

### Requirement: Comparative static-network commute estimate
The system SHALL compute commute accessibility as a comparative estimate over a versioned static LTA/Atlas graph with explicit walk, in-vehicle proxy, transfer, and wait assumptions, and SHALL NOT present the result as a live ETA or timetable truth.

ID: REQ-neighborhood-scoring-012
Source: docs/decision-intelligence/metric-contracts.md#Comparative commute accessibility
Scope: v1-mandatory

#### Scenario: Current-network path is available
- **WHEN** a browser-local landmark and property connect through a complete current graph
- **THEN** the system reports the least-cost estimate, walk/in-vehicle/transfer/wait contributors, graph and formula revisions, route outline, confidence, and limitations
- **AND** comparisons are allowed only under identical graph and penalty revisions

#### Scenario: Frequency evidence is missing
- **WHEN** topology connects the endpoints but compatible service frequency is absent
- **THEN** the result is labeled `topology_only`
- **AND** the missing boarding contributor is explicit and no wait time is fabricated

#### Scenario: No path or graph is available
- **WHEN** endpoints are disconnected or required graph evidence is absent
- **THEN** the system returns respectively `disconnected` or `unavailable`
- **AND** does not silently bridge missing edges or call a live routing API

### Requirement: Current and future commute contexts remain separate
The system SHALL keep current operational and Atlas-backed future network estimates separate and SHALL preserve the future change's lifecycle, timing precision, geometry method, and compatible Atlas revision.

ID: REQ-neighborhood-scoring-013
Source: openspec/changes/add-singapore-change-atlas/specs/future-change-atlas/spec.md#Versioned Change Events
Scope: v1-mandatory

#### Scenario: Visitor explicitly selects future context
- **WHEN** a compatible Atlas future-transport revision is selected
- **THEN** the system computes a separate `future_context` estimate
- **AND** exposes lifecycle and timing uncertainty without blending it into the current result

#### Scenario: Browser-local landmark is shared
- **WHEN** a research view containing commute context is shared
- **THEN** raw landmark coordinates and labels are excluded by default
- **AND** inclusion requires an explicit user action with visible privacy consequences
