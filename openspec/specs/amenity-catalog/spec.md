# Amenity Catalog

## Purpose

Defines the canonical amenity record model, initial Singapore core amenity coverage, temporal validity and operational state, and source reconciliation/deduplication.

## Requirements

### Requirement: Canonical amenity records
The system SHALL store amenities as canonical records with mandatory geolocation, facility typing, and source provenance.

ID: REQ-amenity-catalog-001
Source: [Observed] f1b975a:openspec/specs/amenity-catalog/spec.md#Canonical amenity records
Scope: v1-mandatory

#### Scenario: Amenity record is persisted with required fields
- **WHEN** an amenity is ingested into the catalog
- **THEN** the record includes `amenity_id`, `name`, `facility_family`, `facility_type`, `lat`, `lon`, `status`, `effective_from`, `effective_to`, `source_system`, and `source_reference`
- **AND** `facility_family` is one of `train_station`, `bus_stop`, `hawker_centre`, `shopping_mall`, or `supermarket` for the initial rollout

#### Scenario: Incomplete amenity record is rejected
- **WHEN** an ingested amenity is missing `lat`, `lon`, or `facility_type`
- **THEN** the system rejects the record from publication
- **AND** writes a validation error with source and record reference for operator triage

### Requirement: Initial Singapore core amenity coverage
The system SHALL publish a complete baseline for Singapore train stations, bus stops, hawker centres, shopping malls, and supermarkets.

ID: REQ-amenity-catalog-002
Source: [Observed] f1b975a:openspec/specs/amenity-catalog/spec.md#Initial Singapore core amenity coverage
Scope: v1-mandatory

#### Scenario: Train station baseline is complete
- **WHEN** the train station baseline load completes
- **THEN** every station in the authoritative source snapshot is present as a canonical amenity record
- **AND** each station record includes line association metadata for overlay rendering

#### Scenario: Non-rail core amenity baselines are complete
- **WHEN** bus stop, hawker centre, shopping mall, and supermarket baseline loads complete
- **THEN** every source record in scope is represented in the canonical catalog
- **AND** each record is tagged with a stable source reference for reconciliation

### Requirement: Temporal validity and operational state
The system SHALL model amenity validity windows and lifecycle state to support as-of queries.

ID: REQ-amenity-catalog-003
Source: [Observed] f1b975a:openspec/specs/amenity-catalog/spec.md#Temporal validity and operational state
Scope: v1-mandatory

#### Scenario: Amenity is active for an as-of date
- **WHEN** an amenity has `effective_from <= as_of` and (`effective_to` is null or `effective_to > as_of`)
- **THEN** the amenity is returned in `as_of` query responses
- **AND** its `status` is included in the payload

#### Scenario: Amenity is not active for an as-of date
- **WHEN** an amenity has `effective_from > as_of` or (`effective_to` is not null and `effective_to <= as_of`)
- **THEN** the amenity is excluded from active responses for that `as_of`
- **AND** it remains queryable in historical/audit views

### Requirement: Source reconciliation and deduplication
The system SHALL reconcile overlapping source records into one canonical amenity entity.

ID: REQ-amenity-catalog-004
Source: [Observed] f1b975a:openspec/specs/amenity-catalog/spec.md#Source reconciliation and deduplication
Scope: v1-mandatory

#### Scenario: Duplicate source records map to one amenity
- **WHEN** two ingested records refer to the same physical facility
- **THEN** the system links both source references to one canonical `amenity_id`
- **AND** preserves raw source identifiers for traceability

#### Scenario: Source disagreement is resolved deterministically
- **WHEN** sources disagree on non-key attributes such as display name
- **THEN** the system applies a configured source-priority policy for canonical values
- **AND** preserves overridden values in source-level audit data
