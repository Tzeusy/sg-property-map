# Fixture Snapshots

## Purpose

Defines the project-wide contract for testing external data ingestion: every external data entry point SHALL have a captured real-response fixture, a loader utility for tests, a capture CLI for re-acquisition, and freshness monitoring in CI.

## Requirements

### Requirement: Snapshot fixture directory structure
The system SHALL store captured API response fixtures in `src/test/fixtures/snapshots/` organized by source name, with each source directory containing response files and a metadata sidecar.

ID: REQ-fixture-snapshots-001
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Snapshot fixture directory structure
Scope: v1-mandatory

#### Scenario: Source directory contains response and metadata
- **WHEN** a snapshot is captured for a source
- **THEN** the response file is stored at `src/test/fixtures/snapshots/<source_name>/<filename>` where filename reflects the response type (e.g., `search_results.html`, `transactions.json`)
- **AND** a metadata sidecar is stored at `src/test/fixtures/snapshots/<source_name>/_metadata.json`

#### Scenario: Metadata sidecar records capture provenance
- **WHEN** a snapshot is captured
- **THEN** the `_metadata.json` file SHALL contain `captured_at` (ISO 8601 UTC timestamp), `url` (the URL that was fetched), `http_status` (integer status code), `content_type` (response Content-Type header), and `notes` (human-readable description)

#### Scenario: All external data entry points have snapshots
- **WHEN** the test suite is set up for the first time
- **THEN** snapshot directories SHALL exist for all external data sources: `propertyguru`, `ninety_nine_co`, `srx`, `edgeprop`, `ura`, `onemap`, `data_gov_sg`, `nominatim`, `lta_datamall_bus_stops`, `lta_datamall_bus_routes`, `lta_datamall_bus_services`, and `lta_train_stations`

#### Scenario: Multiple fixture variants per source
- **WHEN** tests require different response shapes for a source (e.g., empty results, pagination, error responses)
- **THEN** additional fixture files SHALL be stored alongside the primary fixture in the same source directory (e.g., `search_results_empty.html`, `search_results_page2.html`)
- **AND** only the primary fixture is required to be a real API capture; variants MAY be derived or hand-crafted

### Requirement: Snapshot loader utility
The system SHALL provide a `SnapshotLoader` class in `src/test/fixtures/snapshots/__init__.py` that loads fixture files by source name and filename.

ID: REQ-fixture-snapshots-002
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Snapshot loader utility
Scope: v1-mandatory

#### Scenario: Load text fixture
- **WHEN** a test calls `SnapshotLoader.load_text(source, filename)`
- **THEN** the loader SHALL return the file contents of `src/test/fixtures/snapshots/<source>/<filename>` as a string
- **AND** SHALL raise `FileNotFoundError` if the file does not exist

#### Scenario: Load JSON fixture
- **WHEN** a test calls `SnapshotLoader.load_json(source, filename)`
- **THEN** the loader SHALL parse and return the JSON contents of `src/test/fixtures/snapshots/<source>/<filename>` as a dict or list
- **AND** SHALL raise `FileNotFoundError` if the file does not exist
- **AND** SHALL raise `json.JSONDecodeError` if the file is not valid JSON

#### Scenario: Load metadata
- **WHEN** a test or script calls `SnapshotLoader.metadata(source)`
- **THEN** the loader SHALL return the parsed contents of `src/test/fixtures/snapshots/<source>/_metadata.json` as a dict

### Requirement: Shared StubStrategy
The system SHALL provide a single shared `StubStrategy` implementation in `src/test/fixtures/stub_strategy.py` that all collector tests import, replacing the per-file copy-pasted implementations.

ID: REQ-fixture-snapshots-003
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Shared StubStrategy
Scope: v1-mandatory

#### Scenario: StubStrategy injects pre-set responses
- **WHEN** a `StubStrategy` is created with a `pages` dict mapping URL substrings to response strings and/or a `default` fallback string
- **THEN** calling `fetch_page(url)` SHALL return the response string whose key is found in the URL, or the default if no key matches

#### Scenario: StubStrategy records fetched URLs
- **WHEN** `fetch_page(url)` is called on a `StubStrategy`
- **THEN** the URL SHALL be appended to the `fetched_urls` list for test assertions

#### Scenario: StubStrategy loaded with snapshot fixture
- **WHEN** a collector test needs a realistic response
- **THEN** it SHALL load the fixture via `SnapshotLoader` and pass it to `StubStrategy` as the default or page-keyed response

### Requirement: Capture CLI
The system SHALL provide a `capture-fixture` CLI entry point (registered in `pyproject.toml [project.scripts]`) that fetches real API responses and saves them as fixture files.

ID: REQ-fixture-snapshots-004
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Capture CLI
Scope: v1-mandatory

#### Scenario: Capture a single HTTP-based source
- **WHEN** a user runs `uv run capture-fixture <source_name>` for an HTTP-based source (propertyguru, ura, onemap, data_gov_sg, nominatim, lta_datamall_bus_stops, lta_datamall_bus_routes, lta_datamall_bus_services)
- **THEN** the CLI SHALL fetch the configured URL using httpx
- **AND** save the response body to the source's fixture directory
- **AND** write or overwrite the `_metadata.json` sidecar with capture provenance

#### Scenario: Capture an LTA DataMall source
- **WHEN** a user runs `uv run capture-fixture lta_datamall_bus_stops` (or `lta_datamall_bus_routes` or `lta_datamall_bus_services`)
- **THEN** the CLI SHALL fetch the first page (500 records) from the corresponding LTA DataMall endpoint using the `AccountKey` header with `LTA_DATAMALL_API_KEY` from `.env`
- **AND** save the JSON response to `src/test/fixtures/snapshots/<source_name>/` (e.g., `bus_stops.json`)
- **AND** write `_metadata.json` with the LTA DataMall endpoint URL and capture timestamp

#### Scenario: Capture a shapefile-derived source
- **WHEN** a user runs `uv run capture-fixture lta_train_stations`
- **THEN** the CLI SHALL run the shapefile extraction method against the committed shapefile
- **AND** save a representative sample (e.g., first 20 records) of the transformed output as JSON to `src/test/fixtures/snapshots/lta_train_stations/train_stations.json`
- **AND** write `_metadata.json` with the LTA DataMall download URL, shapefile path, capture timestamp, and standard provenance keys (`captured_at`, `url`, `http_status`, `content_type`, `notes`)

#### Scenario: Capture a Playwright-based source
- **WHEN** a user runs `uv run capture-fixture <source_name>` for a Playwright-based source (ninety_nine_co, srx, edgeprop)
- **THEN** the CLI SHALL launch a headless browser using the existing Playwright strategy
- **AND** navigate to the configured search URL, wait for rendering
- **AND** save the rendered DOM HTML to the source's fixture directory
- **AND** write or overwrite the `_metadata.json` sidecar

#### Scenario: Capture all sources
- **WHEN** a user runs `uv run capture-fixture --all`
- **THEN** the CLI SHALL capture fixtures for all configured sources sequentially
- **AND** report success/failure for each source

#### Scenario: Capture requires credentials
- **WHEN** a source requires API credentials (e.g., URA access key, OneMap token, LTA DataMall API key)
- **THEN** the CLI SHALL read credentials from the `.env` file via the standard settings loader
- **AND** SHALL exit with a clear error message naming the missing environment variable if credentials are not available

#### Scenario: Capture respects rate limits
- **WHEN** capturing from any source
- **THEN** the CLI SHALL use the same rate limiting and retry logic as the production collectors

### Requirement: Freshness monitoring
The system SHALL provide a freshness check that reports snapshot age via the capture CLI and runs in CI as a non-blocking warning.

ID: REQ-fixture-snapshots-005
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Freshness monitoring
Scope: v1-mandatory

#### Scenario: Check freshness of all snapshots
- **WHEN** a user runs `uv run capture-fixture --check-freshness`
- **THEN** the CLI SHALL read `_metadata.json` for each source directory in `src/test/fixtures/snapshots/`
- **AND** compute the age of each snapshot from `captured_at` to the current UTC time
- **AND** print a summary table showing source name, capture date, and age in days

#### Scenario: Warn on stale snapshots
- **WHEN** `--check-freshness` is run with `--max-age-days=N` (default 90)
- **THEN** the CLI SHALL emit a warning for each snapshot older than N days
- **AND** exit with code 0 (warnings do not fail the build)

#### Scenario: Missing metadata treated as stale
- **WHEN** a source directory exists but has no `_metadata.json`
- **THEN** the freshness check SHALL report that source as "unknown age — metadata missing" and emit a warning

#### Scenario: CI freshness step
- **WHEN** the CI pipeline runs
- **THEN** a step SHALL execute `uv run capture-fixture --check-freshness --max-age-days=90` with `continue-on-error: true`
- **AND** stale fixture warnings SHALL be visible in CI output but SHALL NOT block the pipeline

### Requirement: Fixture coverage contract
The system SHALL enforce a project-wide convention that every external data ingestion path has a corresponding snapshot fixture.

ID: REQ-fixture-snapshots-006
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#Fixture coverage contract
Scope: v1-mandatory

#### Scenario: New collector requires snapshot fixture
- **WHEN** a new collector or external data source is added to the system
- **THEN** a corresponding snapshot directory with at least one captured response fixture and a `_metadata.json` SHALL be created in `src/test/fixtures/snapshots/`

#### Scenario: Collector tests use snapshot fixtures
- **WHEN** a collector test needs to mock an external API response
- **THEN** it SHALL load the response from a snapshot fixture via `SnapshotLoader` rather than defining inline HTML or JSON constants in the test file

#### Scenario: Inline fixture constants removed
- **WHEN** a collector test file previously contained inline response constants (e.g., `SAMPLE_LISTING_HTML`, `_SAMPLE_URA_RESPONSE`)
- **THEN** those constants SHALL be replaced with `SnapshotLoader` calls and the inline definitions removed

### Requirement: LTA DataMall snapshot fixtures for adapter tests
The system SHALL provide captured LTA DataMall API response fixtures that geodata adapter tests use via SnapshotLoader instead of inline JSON stubs.

ID: REQ-fixture-snapshots-007
Source: [Observed] f1b975a:openspec/specs/fixture-snapshots/spec.md#LTA DataMall snapshot fixtures for adapter tests
Scope: v1-mandatory

#### Scenario: Adapter unit tests load from snapshot fixtures
- **WHEN** a geodata adapter test needs realistic LTA DataMall data for `bus_stop`, `bus_route`, or `bus_service`
- **THEN** it SHALL load the response from a snapshot fixture via `SnapshotLoader.load_json(source_name, filename)` rather than defining inline JSON constants
- **AND** the fixture SHALL contain the raw LTA DataMall response structure (with `odata.metadata` and `value` array)

#### Scenario: Train station adapter tests load from snapshot fixtures
- **WHEN** a geodata adapter test needs realistic train station data
- **THEN** it SHALL load the transformed shapefile output from `SnapshotLoader.load_json("lta_train_stations", "train_stations.json")`
- **AND** the fixture SHALL contain records in shapefile-derived adapter input format (for example `stn_nam_de`, `lat`, `lon`, and optional station-code enrichment fields)
