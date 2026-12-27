# Property Map Data Catalog

## Purpose

Defines the static property map data catalog covering dataset discovery, search, sorting, full filtered CSV export, plain-language field definitions, and bidirectional navigation with the map.

## Requirements

### Requirement: The catalog lists every dataset
The catalog SHALL present every dataset the map uses, grouped as Public Transport and Roads, Amenities, Education, Health and Safety, Recreation, Residential, and Market Data, with description, source links, row count and data date.

ID: REQ-property-map-data-catalog-001
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why; about/heart-and-soul/v1.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Nothing hidden
- **WHEN** the map uses a dataset
- **THEN** the catalog contains an entry for it

#### Scenario: Retained datasets
- **WHEN** the catalog opens
- **THEN** all 22 datasets offered by the previous catalog are present

### Requirement: Rows can be searched, sorted and exported
Each dataset SHALL offer search, sorting, and CSV export of the rows matching the current search.

ID: REQ-property-map-data-catalog-002
Source: web/src/ui/Catalog.tsx
Scope: v1-mandatory

#### Scenario: Export
- **WHEN** the visitor exports a filtered dataset
- **THEN** the file contains every matching row, not only the visible page
- **AND** it names the source and data date

#### Scenario: Large dataset
- **WHEN** the visitor opens a transaction dataset
- **THEN** the newest rows appear without downloading the whole dataset
- **AND** searching or sorting all rows first states the download size and asks to proceed

### Requirement: Fields are defined
Each dataset SHALL define its fields, units, derivation and known limitations in plain language.

ID: REQ-property-map-data-catalog-003
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Derived field
- **WHEN** a field is calculated rather than observed
- **THEN** its definition says so and states the calculation

### Requirement: Catalog and map lead to each other
The catalog SHALL open any located row on the map, and each measure or signal on the map SHALL link to its catalog entry.

ID: REQ-property-map-data-catalog-004
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Experience
Scope: v1-mandatory

#### Scenario: Row to map
- **WHEN** the visitor chooses "Show on map" for a row
- **THEN** the map centres on it and going back returns to the same row, search and sort

#### Scenario: Direct address
- **WHEN** a dataset's address is opened directly
- **THEN** that dataset appears without the map having to load first

## Source References

- `about/heart-and-soul/vision.md`, `about/heart-and-soul/v1.md`
