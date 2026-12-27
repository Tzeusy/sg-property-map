# School Type Classification

## Purpose

Classifies schools by education level (primary, secondary, JC) using MOE `mainlevel_code`, enabling per-level map filtering in the frontend.

## Requirements

### Requirement: School level extraction from MOE dataset
The geodata ingestion pipeline SHALL extract the `mainlevel_code` field from the MOE schools dataset and map it to a normalized school subtype.

ID: REQ-school-type-classification-001
Source: [Observed] f1b975a:openspec/specs/school-type-classification/spec.md#School level extraction from MOE dataset
Scope: v1-mandatory

#### Scenario: Primary school classification
- **WHEN** a school record has `mainlevel_code` equal to `"PRIMARY"`
- **THEN** the school SHALL be assigned subtype `primary_school`

#### Scenario: Secondary school classification
- **WHEN** a school record has `mainlevel_code` equal to `"SECONDARY"`
- **THEN** the school SHALL be assigned subtype `secondary_school`

#### Scenario: Junior college classification
- **WHEN** a school record has `mainlevel_code` equal to `"JUNIOR COLLEGE"`
- **THEN** the school SHALL be assigned subtype `junior_college`

#### Scenario: Mixed level classification
- **WHEN** a school record has `mainlevel_code` equal to `"MIXED LEVELS"` or any other unrecognized value
- **THEN** the school SHALL be assigned subtype `mixed_level`

#### Scenario: Missing mainlevel_code
- **WHEN** a school record has no `mainlevel_code` field
- **THEN** the school SHALL be assigned subtype `mixed_level`

### Requirement: School subtype FacilityType records
The database SHALL contain `FacilityType` rows for each school subtype under the `school` facility family.

ID: REQ-school-type-classification-002
Source: [Observed] f1b975a:openspec/specs/school-type-classification/spec.md#School subtype FacilityType records
Scope: v1-mandatory

#### Scenario: Subtype rows exist after migration
- **WHEN** the Alembic migration is applied
- **THEN** `FacilityType` rows with codes `primary_school`, `secondary_school`, `junior_college`, and `mixed_level` SHALL exist under the `school` family
- **AND** the original `school` FacilityType row SHALL be removed

### Requirement: Canonical publication assigns school subtypes
The geodata publication pipeline SHALL assign each school amenity to the correct subtype `FacilityType` based on the extracted school level.

ID: REQ-school-type-classification-003
Source: [Observed] f1b975a:openspec/specs/school-type-classification/spec.md#Canonical publication assigns school subtypes
Scope: v1-mandatory

#### Scenario: Subtype assignment during publication
- **WHEN** a school source snapshot is published to canonical amenity tables
- **THEN** each amenity SHALL reference the `FacilityType` matching its extracted subtype (e.g., `primary_school`, `secondary_school`)

#### Scenario: Re-publication reclassifies existing schools
- **WHEN** canonical publication runs and existing `school`-typed amenities are present
- **THEN** those amenities SHALL be reclassified to the appropriate subtype

### Requirement: Frontend per-level school toggles
The frontend geo overlay panel SHALL display separate toggles for each school subtype instead of a single "Schools" toggle.

ID: REQ-school-type-classification-004
Source: [Observed] f1b975a:openspec/specs/school-type-classification/spec.md#Frontend per-level school toggles
Scope: v1-mandatory

#### Scenario: School subtype toggles displayed
- **WHEN** the user opens the geo overlay panel
- **THEN** the panel SHALL show toggles for "Primary Schools", "Secondary Schools", and "Junior Colleges"
- **AND** the single "Schools" toggle SHALL no longer appear

#### Scenario: Independent toggle state
- **WHEN** the user enables "Primary Schools" but not "Secondary Schools"
- **THEN** only primary school markers SHALL appear on the map

#### Scenario: Mixed level schools visible under all subtypes
- **WHEN** a school has subtype `mixed_level`
- **THEN** it SHALL appear when any school subtype toggle is enabled
