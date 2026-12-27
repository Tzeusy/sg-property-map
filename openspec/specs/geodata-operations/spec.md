# Geodata Operations

## Purpose

Defines geodata runtime operations: scheduler cadence, manual trigger endpoints, canonical publication, public export orchestration, and geo-facing API contracts used by the web map.

## Requirements

### Requirement: Scheduled geodata operations
The scheduler SHALL run recurring geodata ingestion, freshness, and publication jobs.

ID: REQ-geodata-operations-001
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Scheduled geodata operations
Scope: v1-mandatory

#### Scenario: Geodata baseline ingestion cadence
- **WHEN** jobs are registered on startup
- **THEN** `geodata_baseline_ingestion` is scheduled monthly (day 1, 02:00 SGT)

#### Scenario: Geodata freshness cadence
- **WHEN** jobs are registered on startup
- **THEN** `geodata_transport_refresh`, `geodata_food_retail_refresh`, `geodata_sports_facility_refresh`, and `geodata_community_facility_refresh` are scheduled monthly

#### Scenario: Canonical publish cadence
- **WHEN** jobs are registered on startup
- **THEN** `geodata_canonical_publish` is scheduled monthly (day 1, 04:30 SGT)

### Requirement: Dataset-scoped URA transaction cadences
The scheduler SHALL run sales and rental URA syncs as separate recurring jobs.

ID: REQ-geodata-operations-002
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Dataset-scoped URA transaction cadences
Scope: v1-mandatory

#### Scenario: Sales dataset schedule
- **WHEN** jobs are registered
- **THEN** `ura_transaction_sync_sale` runs weekly (Sunday 03:00 SGT)

#### Scenario: Rental dataset schedule
- **WHEN** jobs are registered
- **THEN** `ura_transaction_sync_rental` runs monthly (day 1, 03:30 SGT)

### Requirement: Manual ingestion triggers
The API SHALL expose manual ingestion triggers for periodic jobs.

ID: REQ-geodata-operations-003
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Manual ingestion triggers
Scope: v1-mandatory

#### Scenario: Trigger all periodic ingestions
- **WHEN** `POST /api/pipeline/trigger-ingestions` is called
- **THEN** the API dispatches URA sale sync, URA rental sync, geodata baseline ingestion, geodata school ingestion, geodata preschool ingestion, geodata childcare ingestion, geodata hospital ingestion, geodata park ingestion, geodata police-station ingestion, and geodata canonical publish as background tasks
- **AND** responds with HTTP 202 and dispatched job keys

#### Scenario: Trigger canonical publish on demand
- **WHEN** `POST /api/pipeline/geodata-publish` is called
- **THEN** canonical geodata publication runs immediately for all datasets or requested `dataset_keys`
- **AND** the response returns per-dataset publish/skip/fail results

### Requirement: Dataset-level community-facility ingestion triggers
The ingestion API SHALL expose dataset-level triggers for school, preschool, childcare, hospital, park, and police-station ingestion jobs.

ID: REQ-geodata-operations-004
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Dataset-level community-facility ingestion triggers
Scope: v1-mandatory

#### Scenario: Dataset-level school trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_school_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `school`
- **AND** responds with HTTP 202 when accepted

#### Scenario: Dataset-level preschool trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_preschool_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `preschool`
- **AND** responds with HTTP 202 when accepted

#### Scenario: Dataset-level childcare trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_childcare_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `childcare`
- **AND** responds with HTTP 202 when accepted

#### Scenario: Dataset-level hospital trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_hospital_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `hospital`
- **AND** responds with HTTP 202 when accepted

#### Scenario: Dataset-level park trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_park_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `park`
- **AND** responds with HTTP 202 when accepted

#### Scenario: Dataset-level police-station trigger
- **WHEN** `POST /api/pipeline/trigger-ingestions/geodata_police_station_ingestion` is called
- **THEN** the API dispatches a background ingestion job scoped to dataset key `police_station`
- **AND** responds with HTTP 202 when accepted

### Requirement: Geodata ops observability endpoint
The API SHALL expose per-family freshness and alert status for geodata operations.

ID: REQ-geodata-operations-005
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Geodata ops observability endpoint
Scope: v1-mandatory

#### Scenario: Admin status read
- **WHEN** `GET /api/admin/geodata-status` is called
- **THEN** the API returns family-level freshness records with `fetched_at`, `published_at`, `freshness_state`, and active alert markers

### Requirement: Geo map API contracts
The API SHALL expose map-ready geodata payloads for amenities, transit overlays, and neighborhood scoring.

ID: REQ-geodata-operations-006
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Geo map API contracts
Scope: v1-mandatory

#### Scenario: Amenities feed
- **WHEN** `GET /api/geo/amenities` is called with optional bounds/type filters
- **THEN** the response returns bounded, status-filtered amenity features and totals
- **AND** school subtypes (`primary_school`, `secondary_school`, `junior_college`, `mixed_level`) SHALL be accepted as valid `facility_type` filter values

#### Scenario: Transit overlay feed
- **WHEN** `GET /api/geo/transit-overlay` is called with optional bounds
- **THEN** the response returns line segments and station memberships suitable for frontend rendering

#### Scenario: Neighborhood score feed
- **WHEN** `GET /api/geo/neighborhood-score` is called with subject coordinates and optional weight overrides
- **THEN** the response returns a weighted amenity score plus contribution breakdown

### Requirement: Transport identity styling contract
The backend SHALL publish transport identity style tokens while leaving non-transport theme ownership to the frontend.

ID: REQ-geodata-operations-007
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Transport identity styling contract
Scope: v1-mandatory

#### Scenario: Transport style endpoint
- **WHEN** `GET /api/geo/transport-style` is called
- **THEN** the API returns stable transport line metadata and style tokens with explicit ownership semantics

### Requirement: Public geodata export orchestration
The geodata operations capability SHALL support CLI export of map-ready public geodata artifacts from the current published geodata state.

ID: REQ-geodata-operations-008
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Public geodata export orchestration
Scope: v1-mandatory

#### Scenario: Public export emits map-ready geodata
- **WHEN** an operator runs the public map export CLI with geodata included
- **THEN** the export reads the current published geodata state from application storage
- **AND** it emits map-ready static artifacts for the public site without calling geo-facing HTTP APIs

#### Scenario: Dataset-scoped geodata export
- **WHEN** an operator scopes the public export to a subset of geodata datasets
- **THEN** only the selected geodata artifact groups are regenerated
- **AND** the export preserves the same manifest and path contract for those datasets

### Requirement: Public export includes geodata freshness metadata
The geodata operations capability SHALL publish the metadata needed by the public shell to show dataset freshness and overlay provenance.

ID: REQ-geodata-operations-009
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Public export includes geodata freshness metadata
Scope: v1-mandatory

#### Scenario: Export records overlay as-of metadata
- **WHEN** geodata artifacts are generated for the public site
- **THEN** the export records the resolved geodata `as_of` or publication timestamp for each overlay family
- **AND** the public frontend can display overlay freshness without calling operational status endpoints

### Requirement: Public export is staging-safe
The geodata operations capability SHALL protect the active public artifact set from partial replacement during failed export runs.

ID: REQ-geodata-operations-010
Source: [Observed] f1b975a:openspec/specs/geodata-operations/spec.md#Public export is staging-safe
Scope: v1-mandatory

#### Scenario: Geodata export failure preserves previous published output
- **WHEN** the public export fails while generating or validating geodata artifacts
- **THEN** the previously active public geodata artifact set remains the one referenced by the active manifest
- **AND** no partially generated overlay payload becomes discoverable by the public frontend
