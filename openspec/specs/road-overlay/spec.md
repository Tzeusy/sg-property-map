# Road Overlay

## Purpose

Defines the road network overlay feature: data ingestion from data.gov.sg, backend topology models and API endpoint, frontend polyline rendering, per-road toggle state, and static-snapshot-first loading strategy for expressways and major roads.

## Requirements

### Requirement: Road network topology for overlay rendering
The system SHALL model Singapore road overlays as structured line and segment topology, supporting expressway and major road classifications.

ID: REQ-road-overlay-001
Source: [Observed] f1b975a:openspec/specs/road-overlay/spec.md#Road network topology for overlay rendering
Scope: v1-mandatory

#### Scenario: Road line and segment topology is persisted
- **WHEN** road overlay data is ingested from data.gov.sg dataset `d_10480c0b59e65663dfae1028ff4aa8bb`
- **THEN** each road line includes `road_line_id`, `name`, `road_class` (expressway or major_road), and `color_hex`
- **AND** each road line segment includes `segment_id`, `road_line_id`, `path_json` (coordinate array), and bbox bounds

#### Scenario: Expressway class is derived from FOLDERPATH
- **WHEN** a GeoJSON feature has `FOLDERPATH` of `Layers/Expressway`
- **THEN** the road line is classified as `expressway`

#### Scenario: Major-road class is derived from FOLDERPATH
- **WHEN** a GeoJSON feature has `FOLDERPATH` of `Layers/Major_Road`
- **THEN** the road line is classified as `major_road`

#### Scenario: Unrelated FOLDERPATH values are ignored
- **WHEN** a GeoJSON feature has another FOLDERPATH value such as a contour line or boundary
- **THEN** the feature is ignored

#### Scenario: Expressway segments grouped by road name
- **WHEN** multiple GeoJSON features share the same expressway NAME (e.g., "AYER RAJAH EXPRESSWAY")
- **THEN** all segments are associated with a single road line entity for that expressway
- **AND** the system recognizes all 10 Singapore expressways: AYE, BKE, CTE, ECP, KJE, KPE, MCE, PIE, SLE, TPE

### Requirement: Road overlay API endpoint
The system SHALL provide a `/geo/road-overlay` endpoint that returns road lines and segments filtered by map bounds.

ID: REQ-road-overlay-002
Source: [Observed] f1b975a:openspec/specs/road-overlay/spec.md#Road overlay API endpoint
Scope: v1-mandatory

#### Scenario: Full road overlay is requested
- **WHEN** the client requests the road overlay for Singapore-wide bounds
- **THEN** the response includes all road lines and their segments
- **AND** each road line includes `road_class`, `name`, `color_hex`, and associated segments with coordinate paths

#### Scenario: Bounds-filtered road overlay is requested
- **WHEN** the client requests the road overlay with bbox parameters
- **THEN** only road segments intersecting the bbox are returned
- **AND** each returned segment includes its parent road line metadata

#### Scenario: Road class filter applied
- **WHEN** the client requests the road overlay with a `road_class` filter (e.g., `expressway`)
- **THEN** only roads matching the specified class are returned

### Requirement: Road overlay polyline rendering
The system SHALL render road lines as Leaflet Polyline layers on the map, styled per road class.

ID: REQ-road-overlay-003
Source: [Observed] f1b975a:openspec/specs/road-overlay/spec.md#Road overlay polyline rendering
Scope: v1-mandatory

#### Scenario: Expressway rendering
- **WHEN** an expressway toggle is enabled
- **THEN** that expressway's segments are rendered as polylines with the expressway's assigned color
- **AND** line weight and style distinguish expressways from transit lines

#### Scenario: Major road rendering
- **WHEN** the major roads toggle is enabled
- **THEN** major road segments within the viewport are rendered as polylines in a uniform muted color
- **AND** major roads render at a lower z-index than expressways

#### Scenario: Road overlay disabled
- **WHEN** all road toggles are disabled
- **THEN** no road polylines are rendered on the map
- **AND** no road overlay API request is made

### Requirement: Road overlay data loading strategy
The system SHALL load road overlay data from static snapshot artifacts as the primary source in all runtime modes. The `/geo/road-overlay` API SHALL serve as a fallback when the static snapshot is unavailable or stale.

ID: REQ-road-overlay-004
Source: [Observed] f1b975a:openspec/specs/road-overlay/spec.md#Road overlay data loading strategy
Scope: v1-mandatory

#### Scenario: Road overlay snapshot exported
- **WHEN** the static export pipeline runs
- **THEN** road overlay data (all road lines and segments) SHALL be exported as a snapshot artifact
- **AND** the snapshot includes all expressways and major roads with their geometry and metadata

#### Scenario: Full mode resolves road overlay from static snapshot first
- **WHEN** the active runtime mode is `full` and a road toggle is enabled
- **THEN** the frontend SHALL attempt to load road data from the static snapshot artifact first
- **AND** only fall back to the live `/geo/road-overlay` API if the snapshot is unavailable

#### Scenario: Static-public mode resolves road overlay from snapshot only
- **WHEN** the active runtime mode is `static-public` and a road toggle is enabled
- **THEN** road polylines are rendered from the exported snapshot dataset
- **AND** no live `/geo/road-overlay` API request is made

#### Scenario: Road overlay snapshot freshness metadata
- **WHEN** road overlay data is active in any runtime mode
- **THEN** the as-of date displayed in the Geo Overlays section reflects the data source date
- **AND** when loaded from static snapshot, the freshness metadata is derived from the static export manifest

### Requirement: Road overlay toggle state
The system SHALL maintain per-road toggle state with all toggles defaulting to off.

ID: REQ-road-overlay-005
Source: [Observed] f1b975a:openspec/specs/road-overlay/spec.md#Road overlay toggle state
Scope: v1-mandatory

#### Scenario: Default road overlay state
- **WHEN** the map loads with no restored state
- **THEN** all expressway toggles (AYE, BKE, CTE, ECP, KJE, KPE, MCE, PIE, SLE, TPE) are disabled
- **AND** the major roads toggle is disabled

#### Scenario: Individual expressway toggled
- **WHEN** the user enables a specific expressway (e.g., CTE)
- **THEN** only that expressway's polylines are rendered
- **AND** other expressways remain in their current state

#### Scenario: Road toggle state persisted
- **WHEN** the user changes any road toggle
- **THEN** the toggle state is persisted to localStorage as part of MapViewState
- **AND** the state is restored on page refresh
