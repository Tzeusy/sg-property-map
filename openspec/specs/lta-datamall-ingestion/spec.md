# LTA DataMall Ingestion

## Purpose

Defines the extraction methods, credential management, adapters, source policies, and enrichment logic for ingesting bus and train geodata from LTA DataMall (REST API and static shapefiles).

## Requirements

### Requirement: LTA DataMall API extraction method
The system SHALL support an `lta_datamall_api` extraction method in the geodata source config that fetches paginated JSON data from the LTA DataMall REST API.

ID: REQ-lta-datamall-ingestion-001
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#LTA DataMall API extraction method
Scope: v1-mandatory

#### Scenario: Paginated fetch consumes all pages
- **WHEN** `load_source_payload_async` is called with a source whose `extraction_method` is `lta_datamall_api`
- **THEN** the system SHALL send GET requests to `https://datamall2.mytransport.sg/ltaodataservice/<dataset_id>` with the `AccountKey` header set to the resolved API key
- **AND** SHALL increment the `$skip` query parameter by 500 on each subsequent request
- **AND** SHALL collect all records from the `value` array across pages until the `value` array is empty
- **AND** SHALL return the combined records as a single `list[dict]`

#### Scenario: Field names are lowercased
- **WHEN** the LTA DataMall API returns records with PascalCase field names (e.g., `BusStopCode`, `Description`, `Latitude`)
- **THEN** the extraction method SHALL lowercase all field keys before returning them (e.g., `busstopcode`, `description`, `latitude`)

#### Scenario: Missing API key is rejected
- **WHEN** `load_source_payload_async` is called with `extraction_method` `lta_datamall_api` and the API key is empty or not provided
- **THEN** the system SHALL raise `ValueError` with a message naming the required credential (`LTA_DATAMALL_API_KEY`)

#### Scenario: HTTP errors are propagated
- **WHEN** the LTA DataMall API responds with a non-2xx HTTP status code
- **THEN** the system SHALL raise `httpx.HTTPStatusError`
- **AND** transient status codes (429, 500, 502, 503, 504) SHALL be eligible for retry by the existing baseline ingestion retry logic

### Requirement: Shapefile extraction method
The system SHALL support a `shapefile` extraction method in the geodata source config that reads ESRI shapefiles from the local filesystem and reprojects coordinates from SVY21 to WGS84 at runtime.

ID: REQ-lta-datamall-ingestion-002
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#Shapefile extraction method
Scope: v1-mandatory

#### Scenario: Shapefile is read and records are returned
- **WHEN** `load_source_payload_async` is called with a source whose `extraction_method` is `shapefile` and `path` points to a `.shp` file
- **THEN** the system SHALL read the `.shp` and `.dbf` files using pyshp
- **AND** SHALL return one dict per shape-record pair with all `.dbf` field names lowercased

#### Scenario: SVY21 polygon geometries are reprojected to WGS84 centroids
- **WHEN** a shapefile contains Polygon geometries in SVY21 projection (EPSG:3414)
- **THEN** the system SHALL reproject coordinates to WGS84 (EPSG:4326) using pyproj
- **AND** SHALL compute the centroid of each polygon's exterior ring
- **AND** SHALL add `lat` and `lon` fields to the record dict with the reprojected centroid coordinates

#### Scenario: SVY21 point geometries are reprojected to WGS84
- **WHEN** a shapefile contains Point geometries in SVY21 projection
- **THEN** the system SHALL reproject each point to WGS84
- **AND** SHALL add `lat` and `lon` fields to the record dict

#### Scenario: Missing shapefile path is rejected
- **WHEN** `load_source_payload_async` is called with `extraction_method` `shapefile` and the `path` is `None` or the file does not exist
- **THEN** the system SHALL raise `ValueError` with a message identifying the source name and missing path

### Requirement: LTA DataMall API key credential management
The system SHALL resolve `LTA_DATAMALL_API_KEY` from operator-managed runtime settings (environment variables or `.env` / `~/secrets/.{ENVIRONMENT}.env`) without embedding credential values in source control, prompts, logs, or static artifacts.

ID: REQ-lta-datamall-ingestion-003
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#LTA DataMall API key credential management
Scope: v1-mandatory

#### Scenario: API key is declared in application settings
- **WHEN** the application settings are loaded
- **THEN** `Settings` SHALL include a `lta_datamall_api_key` field that reads from the `LTA_DATAMALL_API_KEY` environment variable with an empty string default

#### Scenario: Baseline ingestion resolves API key from settings
- **WHEN** the baseline geodata ingestion pipeline resolves credentials for `lta_datamall_api`
- **THEN** it SHALL read `settings.lta_datamall_api_key` directly from runtime settings
- **AND** SHALL fail safely or fall back to the configured `fixture_json` source without logging the credential value when the key is unset

### Requirement: Bus route and bus service dataset adapters
The system SHALL register `bus_route` and `bus_service` as geodata dataset types with adapters that handle non-spatial tabular data.

ID: REQ-lta-datamall-ingestion-004
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#Bus route and bus service dataset adapters
Scope: v1-mandatory

#### Scenario: Bus route adapter parses LTA DataMall payload
- **WHEN** `get_adapter("bus_route")` is called and its `parse()` method receives a list of LTA DataMall BusRoutes records
- **THEN** the adapter SHALL validate required fields and return a `ParsedDataset` with the correct `record_count`, `schema_fields`, and `normalized_payload`
- **AND** SHALL NOT require `lat` or `lon` fields (bus route records have no spatial coordinates)

#### Scenario: Bus service adapter parses LTA DataMall payload
- **WHEN** `get_adapter("bus_service")` is called and its `parse()` method receives a list of LTA DataMall BusServices records
- **THEN** the adapter SHALL validate required fields and return a `ParsedDataset` with the correct `record_count`, `schema_fields`, and `normalized_payload`
- **AND** SHALL NOT require `lat` or `lon` fields (bus service records have no spatial coordinates)

#### Scenario: GEO_DATASET_KEYS includes new datasets
- **WHEN** the geodata adapter registry is loaded
- **THEN** `GEO_DATASET_KEYS` SHALL include `bus_route` and `bus_service` in addition to the existing six dataset keys

### Requirement: Train station shapefile enrichment with station codes
The system SHALL enrich shapefile-derived train station records with standard MRT/LRT station codes via a committed lookup table.

ID: REQ-lta-datamall-ingestion-005
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#Train station shapefile enrichment with station codes
Scope: v1-mandatory

#### Scenario: Station code lookup is applied during ingestion
- **WHEN** the shapefile extraction method loads RapidTransitSystemStation records
- **THEN** the system SHALL match each record's station name (from `stn_nam_de`, after stripping " MRT STATION" or " LRT STATION" suffix and title-casing) against a station code lookup table
- **AND** SHALL produce one output record per station-code for interchange stations (e.g., "Marina Bay" produces records for NS27, CE2, TE20)

#### Scenario: Non-station features are filtered out
- **WHEN** the shapefile contains records whose `stn_nam_de` does not contain "STATION" (e.g., depots, BOCC, facility buildings)
- **THEN** those records SHALL be excluded from the output

#### Scenario: Unmatched station name produces warning
- **WHEN** a station name from the shapefile has no entry in the lookup table
- **THEN** the system SHALL log a warning identifying the unmatched name
- **AND** SHALL still produce an output record using a deterministic generated identity (e.g., hash of the normalized name) so the station is not silently dropped

### Requirement: Source policy configuration for LTA DataMall datasets
The system SHALL configure geodata source policies so that LTA DataMall is the primary source for bus and train datasets, with fixture JSON as fallback.

ID: REQ-lta-datamall-ingestion-006
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#Source policy configuration for LTA DataMall datasets
Scope: v1-mandatory

#### Scenario: Bus stop uses LTA DataMall API as primary
- **WHEN** source policies are loaded from `geodata_sources.yaml`
- **THEN** `bus_stop` SHALL have `lta_datamall_api` as the primary extraction method with `dataset_id` set to `BusStops`
- **AND** SHALL have `fixture_json` as a fallback source

#### Scenario: Bus route and bus service are configured
- **WHEN** source policies are loaded
- **THEN** `bus_route` SHALL have `lta_datamall_api` primary with `dataset_id` `BusRoutes` and `fixture_json` fallback
- **AND** `bus_service` SHALL have `lta_datamall_api` primary with `dataset_id` `BusServices` and `fixture_json` fallback

#### Scenario: Train station uses shapefile as primary
- **WHEN** source policies are loaded
- **THEN** `train_station` SHALL have `shapefile` as the primary extraction method with `path` pointing to the committed RapidTransitSystemStation `.shp` file
- **AND** SHALL have `fixture_json` as a fallback source

#### Scenario: Fallback activates when primary fails
- **WHEN** the primary source fetch fails for any LTA DataMall dataset (API error, missing key, shapefile not found)
- **THEN** the pipeline SHALL record a failed snapshot for the primary source
- **AND** SHALL attempt the `fixture_json` fallback
- **AND** SHALL publish from the fallback if it succeeds

### Requirement: Raw shapefile repository layout
The system SHALL store raw LTA shapefile downloads under `config/geodata_baselines/raw/` as production reference data.

ID: REQ-lta-datamall-ingestion-007
Source: [Observed] f1b975a:openspec/specs/lta-datamall-ingestion/spec.md#Raw shapefile repository layout
Scope: v1-mandatory

#### Scenario: Shapefiles are located at the production data path
- **WHEN** the train station shapefile extraction method resolves its source path
- **THEN** the shapefile SHALL exist at `config/geodata_baselines/raw/TrainStation_Aug2025/RapidTransitSystemStation.shp`
- **AND** all associated shapefile components (`.dbf`, `.shx`, `.prj`) SHALL be present in the same directory

#### Scenario: Shapefiles are not stored under test fixtures
- **WHEN** the repository file layout is inspected
- **THEN** no shapefile data SHALL exist under `src/test/fixtures/` for datasets that are consumed by the production ingestion pipeline
