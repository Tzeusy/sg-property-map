# Accessible Singapore Property Data Sources

## Purpose

Research catalog of freely accessible government and public data sources relevant to V2 features. Each source is documented with access method, update frequency, data fields, licensing, and feature applicability.

## Data Sources

### 1. URA Data Service API (Private Property Transactions & Rentals)
- **Status**: Partially integrated in V1 (PMI_Resi_Transaction only)
- **Access**: REST API, free registration, daily token auth
- **Key Services**: PMI_Resi_Transaction (biweekly), PMI_Resi_Rental (monthly), PMI_Resi_Rental_Median (quarterly), PMI_Resi_Developer_Sales (weekly)
- **License**: Singapore Open Data Licence

### 2. HDB Resale Flat Prices (data.gov.sg)
- **Access**: REST API, no key required for testing
- **Update**: Monthly
- **Fields**: month, town, flat_type, block, street_name, storey_range, floor_area_sqm, flat_model, lease_commence_date, remaining_lease, resale_price
- **License**: Singapore Open Data Licence

### 3. HDB Rental Data (data.gov.sg)
- **Datasets**: Individual rental approvals (monthly), median rent by town/type (quarterly), approval counts (quarterly)
- **License**: Singapore Open Data Licence

### 4. BCA Building Information (data.gov.sg)
- **Datasets**: MCST Information, Green Mark Buildings, Building Energy Performance
- **License**: Singapore Open Data Licence

### 5. OneMap APIs (SLA)
- **Status**: Already integrated for geocoding
- **Services**: Address Search, Reverse Geocode, Planning Area APIs, Population Data APIs, Themes API (100+ layers), Routing API
- **License**: Singapore Open Data Licence

### 6. LTA DataMall (Transport)
- **Access**: REST API, free registration
- **Key Endpoints**: BusStops, BusRoutes, BusServices, PassengerVolume, Train Stations (GeoJSON), CarParkAvailability
- **License**: Singapore Open Data Licence

### 7. MOE School Data (data.gov.sg)
- **Datasets**: General Information of Schools (annually), Programmes, School Zones
- **License**: Singapore Open Data Licence

### 8. URA Property Data on data.gov.sg
- **Datasets**: Quarterly transaction aggregates by region, Rental Index, Development Register Map, Master Plan Land Use
- **License**: Singapore Open Data Licence

## Integration Priority

### Phase 1: Core Property Data Expansion
1. URA PMI_Resi_Rental (private rental contracts)
2. HDB Resale Flat Prices
3. HDB Renting Out of Flats

### Phase 2: Neighborhood Intelligence
4. OneMap Themes API (amenity layers)
5. LTA DataMall (transport locations)
6. MOE School Data

### Phase 3: Advanced Analytics
7. OneMap Routing API (walkability)
8. OneMap Planning Area + Population APIs
9. URA PMI_Resi_Rental_Median
10. BCA Green Mark

## Common API Patterns

All data.gov.sg datasets share: `https://data.gov.sg/api/action/datastore_search` with optional `x-api-key` header. Rate limits: 4-20 calls per 10 seconds depending on auth level.

## Requirements

### Requirement: Authoritative source mapping for core amenities
The system SHALL define a primary source and fallback source strategy for each initial amenity family.

ID: REQ-data-sources-001
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Authoritative source mapping for core amenities
Scope: v1-mandatory

#### Scenario: Source policy is configured for each amenity family
- **WHEN** source configuration is loaded
- **THEN** each amenity family (`train_station`, `bus_stop`, `hawker_centre`, `shopping_mall`, `supermarket`, `sports_facility`, `school`, `preschool`, `childcare`, `hospital`, `park`, `police_station`) and each transport dataset (`bus_route`, `bus_service`) SHALL have an explicit primary source and optional fallback sources
- **AND** each source entry defines extraction method and identifier mapping rules

#### Scenario: Primary source is unavailable
- **WHEN** a primary source fetch fails for an amenity family
- **THEN** the pipeline records the failure and attempts fallback sources if configured
- **AND** publication status for the affected family is marked degraded until reconciliation succeeds

#### Scenario: LTA DataMall is the primary source for transport datasets
- **WHEN** source configuration is loaded for `bus_stop`, `bus_route`, and `bus_service`
- **THEN** the primary extraction method SHALL be `lta_datamall_api` with LTA DataMall REST API endpoints
- **AND** `fixture_json` SHALL be configured as the fallback source for each

#### Scenario: LTA shapefile is the primary source for train stations
- **WHEN** source configuration is loaded for `train_station`
- **THEN** the primary extraction method SHALL be `shapefile` with the committed LTA RapidTransitSystemStation shapefile
- **AND** `fixture_json` SHALL be configured as the fallback source

### Requirement: LTA DataMall API rate-limit compliance
The system SHALL enforce ingestion behavior compatible with the LTA DataMall API usage guidelines.

ID: REQ-data-sources-002
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#LTA DataMall API rate-limit compliance
Scope: v1-mandatory

#### Scenario: Paginated requests are sent sequentially
- **WHEN** the `lta_datamall_api` extraction method fetches a multi-page dataset
- **THEN** pagination requests SHALL be sent sequentially (not concurrently)
- **AND** the system SHALL NOT exceed 1 request per second per endpoint

#### Scenario: Transient failures trigger bounded retry
- **WHEN** the LTA DataMall API returns a transient error (429, 500, 502, 503, 504)
- **THEN** the system SHALL retry with exponential backoff (base 1s, multiplier 2x, cap 60s, max 5 attempts) with jitter
- **AND** SHALL NOT retry non-transient 4xx errors (except 429)

### Requirement: Extraction method registry
The system SHALL support seven extraction methods for geodata source payloads: `fixture_json`, `data_gov_sg_api`, `lta_datamall_api`, `shapefile`, `wikipedia_shopping_malls`, `wikipedia_hospitals`, and `basemap_places`.

ID: REQ-data-sources-003
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Extraction method registry
Scope: v1-mandatory

#### Scenario: All extraction methods are dispatchable
- **WHEN** `load_source_payload_async` is called with any of the seven registered extraction methods
- **THEN** the system SHALL dispatch to the corresponding loader implementation
- **AND** SHALL raise `ValueError` for unrecognized extraction methods

### Requirement: HDB public-housing datasets are authoritative transaction sources
The system SHALL register the data.gov.sg HDB rental and resale datasets as first-class, production transaction sources.

ID: REQ-data-sources-004
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#HDB public-housing datasets are authoritative transaction sources
Scope: v1-mandatory

#### Scenario: HDB source policy includes rental and resale datasets
- **WHEN** source configuration is loaded
- **THEN** it SHALL include dataset `d_c9f57187485a850908655db0e8cfe651` for HDB rental approvals and dataset `d_8b84c4ee58e3cfc0ece0d773c8ca6abc` for HDB resale prices
- **AND** each dataset entry SHALL declare extraction method, refresh cadence, and source license metadata

### Requirement: HDB dataset schema contract validation
The system SHALL validate required HDB dataset columns before ingestion and fail safely on incompatible payloads.

ID: REQ-data-sources-005
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#HDB dataset schema contract validation
Scope: v1-mandatory

#### Scenario: Required columns are present
- **WHEN** an HDB dataset payload is fetched
- **THEN** the system SHALL verify required columns for that dataset family (rental vs resale) before normalization starts

#### Scenario: Required columns are missing
- **WHEN** required HDB dataset columns are missing or renamed
- **THEN** the run SHALL be marked degraded for that dataset
- **AND** the system SHALL emit a source-level schema-drift warning

### Requirement: Geocoding contract for non-coordinate amenity sources
The system SHALL geocode address-only amenity sources before publishing map-facing rows.

ID: REQ-data-sources-006
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Geocoding contract for non-coordinate amenity sources
Scope: v1-mandatory

#### Scenario: School rows are geocoded from address and postal signals
- **WHEN** a `school` source row is normalized and source coordinates are absent
- **THEN** the system SHALL build geocoding queries from available address/postal fields
- **AND** SHALL persist canonical latitude/longitude only after a successful geocode result

#### Scenario: Hospital rows are geocoded from extracted list entries
- **WHEN** a `hospital` source row is normalized and source coordinates are absent
- **THEN** the system SHALL geocode using extracted hospital identity fields (name and/or address)

#### Scenario: Unresolved geocodes fail safe
- **WHEN** geocoding cannot resolve a coordinate for a school, preschool, childcare, or hospital row after bounded retries
- **THEN** the row SHALL be marked degraded for operations visibility
- **AND** the row SHALL be excluded from map-ready amenities publication until coordinates resolve

### Requirement: Sports-facility subtype normalization contract
The system SHALL normalize sports-facility rows into stable overlay subtypes used by the map controls.

ID: REQ-data-sources-007
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Sports-facility subtype normalization contract
Scope: v1-mandatory

#### Scenario: Canonical subtypes are derived from source rows
- **WHEN** a `sports_facility` row is normalized
- **THEN** the system assigns one canonical subtype from the configured subtype taxonomy
- **AND** the canonical subtype vocabulary SHALL include at least `badminton_court`, `gymnasium`, `swimming_pool`, and `tennis_court`

#### Scenario: Unknown source category fails safe
- **WHEN** a source row does not match any configured canonical subtype rule
- **THEN** normalization assigns subtype `other`

### Requirement: Ongoing source research and suitability scoring
The system SHALL include a recurring research workflow that evaluates the best scalable data-acquisition options per amenity family, prioritizing free and regularly updatable sources.

ID: REQ-data-sources-008
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Ongoing source research and suitability scoring
Scope: v1-mandatory

#### Scenario: Source research records suitability evidence
- **WHEN** a new amenity family or source candidate is evaluated
- **THEN** the workflow records source URL, access method, expected cadence, license posture, and suitability notes
- **AND** the preferred source is selected only after documenting fallback options

### Requirement: data.gov.sg baseline feasibility for core layers
The system SHALL treat data.gov.sg as a high-feasibility candidate baseline for applicable geodata layers and explicitly evaluate mapped dataset IDs.

ID: REQ-data-sources-009
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#data.gov.sg baseline feasibility for core layers
Scope: v1-mandatory

#### Scenario: data.gov.sg dataset IDs are evaluated
- **WHEN** a core geodata layer has a candidate data.gov.sg dataset
- **THEN** the source research records the dataset identifier and observed payload shape
- **AND** feasibility notes identify whether the dataset can be normalized into the canonical geodata model

### Requirement: data.gov.sg API rate-limit compliance
The system SHALL enforce ingestion behavior compatible with the published data.gov.sg API limits.

ID: REQ-data-sources-010
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#data.gov.sg API rate-limit compliance
Scope: v1-mandatory

#### Scenario: data.gov.sg requests are rate limited
- **WHEN** the ingestion pipeline fetches data.gov.sg resources
- **THEN** requests are bounded by the configured per-host rate limit
- **AND** transient failures use bounded retry with backoff rather than unbounded polling

### Requirement: Refresh cadence and freshness guarantees
The system SHALL apply family-specific refresh cadences and expose freshness metadata.

ID: REQ-data-sources-011
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Refresh cadence and freshness guarantees
Scope: v1-mandatory

#### Scenario: Freshness metadata is published
- **WHEN** geodata is published for an amenity or transport family
- **THEN** the published metadata includes the latest source observation time and configured refresh cadence
- **AND** stale or degraded families are visible to operators

### Requirement: Source schema drift detection
The system SHALL detect upstream schema changes before publishing broken amenity payloads.

ID: REQ-data-sources-012
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Source schema drift detection
Scope: v1-mandatory

#### Scenario: Schema drift blocks unsafe publication
- **WHEN** a source payload is missing required fields or changes incompatible field names
- **THEN** ingestion records schema drift for that source
- **AND** publication of malformed map-facing payloads is blocked or marked degraded

### Requirement: Effective-dated decision-intelligence source governance
The system SHALL govern official market-index, pipeline, policy-rule, and static-network inputs through the signed decision-intelligence registry in addition to existing transaction and geodata source configuration.

ID: REQ-data-sources-013
Source: about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md#Source-safe ingestion
Scope: v1-mandatory

#### Scenario: Registered source release is normalized
- **WHEN** a dependent ingestion processes an admitted source release
- **THEN** it preserves registry revision, source release, fetched-at, content hash, schema revision, row count, effective period, segment/geography keys, and fallback use
- **AND** later source revisions do not overwrite prior normalized history

#### Scenario: Source schema drifts
- **WHEN** required fields, types, segment vocabulary, or period semantics differ from the admitted schema revision
- **THEN** the new release is quarantined as schema drift
- **AND** the last verified release remains available only with stale/degraded freshness

### Requirement: Rejected source decisions remain enforceable
The system SHALL preserve rejected candidate records and SHALL prevent them from becoming production dependencies without a new signed registry revision.

ID: REQ-data-sources-014
Source: openspec/changes/archive/2026-12-27-specify-decision-intelligence-sources/design.md#Decision 1: Use one explicit admission registry with accepted and rejected records
Scope: v1-mandatory

#### Scenario: Rejected source is proposed by an implementation
- **WHEN** implementation references paid REALIS, live Bus Arrival, live OneMap routing as authoritative truth, or commercial bank marketing rates
- **THEN** validation rejects the source dependency
- **AND** reports the registered fallback and rejection rationale
