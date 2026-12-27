# Transit Overlay

## Purpose

Defines the rail network topology model, full train map overlay payload, as-of and construction-aware network state, and overlay symbology metadata for map rendering.

## Requirements

### Requirement: Rail network topology for overlay rendering
The system SHALL model Singapore rail overlays as structured line and station topology.

ID: REQ-transit-overlay-001
Source: [Observed] f1b975a:openspec/specs/transit-overlay/spec.md#Rail network topology for overlay rendering
Scope: v1-mandatory

#### Scenario: Line and station topology is persisted
- **WHEN** transit overlay data is ingested
- **THEN** each rail line includes `line_id`, `line_name`, `line_code`, and ordered geometry segments
- **AND** each station includes `station_code`, `station_name`, `lat`, `lon`, and associated lines

#### Scenario: Interchange station is represented once
- **WHEN** a station serves multiple lines
- **THEN** one station entity is stored with multiple line associations
- **AND** overlay payloads avoid duplicate station markers for the same physical station

### Requirement: Full train map overlay payload
The system SHALL provide a map-ready train overlay that includes all lines and stations in scope.

ID: REQ-transit-overlay-002
Source: [Observed] f1b975a:openspec/specs/transit-overlay/spec.md#Full train map overlay payload
Scope: v1-mandatory

#### Scenario: Full network overlay is requested
- **WHEN** the client requests the train overlay for Singapore-wide bounds
- **THEN** the response includes all active and optionally in-construction lines and stations for the requested `as_of`
- **AND** each station includes status metadata for rendering decisions

#### Scenario: Bounds-filtered overlay is requested
- **WHEN** the client requests the train overlay with map bounds
- **THEN** only line segments intersecting the bounds and stations within bounds are returned
- **AND** topology continuity metadata is included so truncated segments can be rendered correctly

### Requirement: As-of and construction-aware network state
The system SHALL support historical and forward-looking rail overlays by `as_of` date.

ID: REQ-transit-overlay-003
Source: [Observed] f1b975a:openspec/specs/transit-overlay/spec.md#As-of and construction-aware network state
Scope: v1-mandatory

#### Scenario: Under-construction assets are excluded by default
- **WHEN** an overlay request omits `include_construction`
- **THEN** stations and line segments with `status=under_construction` are excluded from the default map payload

#### Scenario: Under-construction assets are included explicitly
- **WHEN** an overlay request sets `include_construction=true`
- **THEN** under-construction stations and segments are included
- **AND** each included asset carries expected service date metadata when available

### Requirement: Overlay symbology metadata
The system SHALL provide styling metadata so clients can render consistent train-map states.

ID: REQ-transit-overlay-004
Source: [Observed] f1b975a:openspec/specs/transit-overlay/spec.md#Overlay symbology metadata
Scope: v1-mandatory

#### Scenario: Client receives state-specific style hints
- **WHEN** a transit overlay payload is returned
- **THEN** each feature includes a `render_state` value (`operational`, `under_construction`, `planned`, `closed`)
- **AND** line color and station marker style tokens are included or derivable from the payload
