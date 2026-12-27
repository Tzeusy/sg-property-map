# Transaction Data

## Purpose

Defines how the system ingests URA transaction data, stores it separately from listings, computes market benchmarks from transaction history, and integrates dual-benchmark scoring with transaction context in reporting.

## Requirements

### Requirement: URA transaction ingestion
The system SHALL ingest private residential property transaction data from the URA Developer API and store it in a dedicated transactions table.

ID: REQ-transaction-data-019
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#URA transaction ingestion
Scope: v1-mandatory

#### Scenario: Successful transaction fetch
- **WHEN** the transaction pipeline runs
- **THEN** the system fetches transaction records from the URA API for all developments in the development registry
- **AND** each transaction is normalized and stored with project, address, size_sqft, property_type, price_sgd or rent_sgd, psf, contract_date, tenure, floor_level, and district

#### Scenario: URA API unavailable
- **WHEN** the URA API returns an error or is unreachable
- **THEN** the system logs the failure
- **AND** existing transaction data is not affected
- **AND** the listing pipeline continues to operate using listing-only benchmarks

#### Scenario: Duplicate transaction skipped
- **WHEN** a transaction record already exists with the same project, address, size, price, and contract_date
- **THEN** the system skips the duplicate without creating a new record

#### Scenario: Area conversion
- **WHEN** URA provides area in square meters
- **THEN** the system converts to square feet (1 sqm = 10.7639 sqft) for consistency with listing data

#### Scenario: Tenure parsed and stored
- **WHEN** a URA transaction includes a tenure string (e.g., "99 yrs lease commencing from 2013")
- **THEN** the system parses `lease_total_years` and `lease_commence_year` from the string
- **AND** stores both the raw tenure string and parsed fields on the transaction record

#### Scenario: Tenure promoted to canonical property
- **WHEN** a transaction is persisted and its canonical property has no tenure set
- **THEN** the system promotes `tenure`, `lease_commence_year`, and `lease_total_years` to the canonical `properties` record
- **AND** existing property tenure values are preserved (first-writer wins)

### Requirement: Transaction pipeline scheduling
The system SHALL run the transaction data pipeline on a separate schedule from the listing pipeline, less frequently due to the monthly nature of URA data updates.

ID: REQ-transaction-data-020
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction pipeline scheduling
Scope: v1-mandatory

#### Scenario: Default transaction schedule
- **WHEN** the pipeline process starts
- **THEN** a transaction collection job is registered with a weekly schedule (default: Sunday 03:00 SGT)

#### Scenario: Transaction pipeline runs independently
- **WHEN** the transaction pipeline runs
- **THEN** it operates independently of any listing pipeline runs
- **AND** does not require any active user requirements to execute (it is global)

### Requirement: Transaction data storage
The system SHALL store transaction data in a dedicated `transactions` table separate from the `listings` table.

ID: REQ-transaction-data-021
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction data storage
Scope: v1-mandatory

#### Scenario: Transaction record stored
- **WHEN** a transaction is ingested from URA
- **THEN** it is stored in the transactions table with: project, address, size_sqft, property_type ("rent" or "buy"), price_sgd, rent_sgd, psf (computed), contract_date, tenure, floor_level, district, source ("URA"), and fetched_at

#### Scenario: Transaction table indexed
- **WHEN** the database is initialized
- **THEN** the transactions table has indexes on (project, property_type, contract_date) for efficient benchmark lookups

### Requirement: Transaction-based market benchmarks
The system SHALL compute market benchmarks from URA transaction data as an additional reference alongside listing-based benchmarks.

ID: REQ-transaction-data-022
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction-based market benchmarks
Scope: v1-mandatory

#### Scenario: Market benchmark computed
- **WHEN** a development has at least 3 transactions of the matching property type within the last 12 months
- **THEN** the system computes a market benchmark PSF as the median PSF of those transactions

#### Scenario: Insufficient transaction data
- **WHEN** a development has fewer than 3 transactions of the matching property type in the last 12 months
- **THEN** no market benchmark is produced for that development
- **AND** deal scoring falls back to listing-only benchmarks

#### Scenario: Market benchmark available alongside listing benchmark
- **WHEN** both a listing benchmark and a market benchmark exist for a development within a requirement
- **THEN** both are available to the Analyst for scoring
- **AND** both are stored in the requirement_listings record

### Requirement: Dual-benchmark deal scoring
The system SHALL score deals against both listing-based and transaction-based benchmarks when transaction data is available.

ID: REQ-transaction-data-023
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Dual-benchmark deal scoring
Scope: v1-mandatory

#### Scenario: Deal scored with both benchmarks
- **WHEN** a listing is scored for a requirement and both listing and market benchmarks exist
- **THEN** the requirement_listings record stores: psf_vs_listing_benchmark_pct, psf_vs_market_benchmark_pct, market_benchmark_psf, and market_benchmark_txn_count

#### Scenario: Deal flagged by market benchmark
- **WHEN** a listing's PSF is below the deal threshold compared to the market benchmark
- **THEN** the listing is flagged as a deal even if it is not below the listing benchmark
- **AND** the deal flag indicates which benchmark triggered it

#### Scenario: Market benchmark adds confidence
- **WHEN** a listing is flagged as a deal by both listing and market benchmarks
- **THEN** the deal is marked with higher confidence than a deal flagged by only one benchmark

#### Scenario: Scoring falls back without transaction data
- **WHEN** no market benchmark exists for a development
- **THEN** deal scoring uses listing-only benchmarks (existing behavior)
- **AND** the market benchmark fields are null in the requirement_listings record

### Requirement: Transaction context in reporting
The system SHALL include transaction-based market context in deal reports, listing details, and fact packs when available.

ID: REQ-transaction-data-024
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction context in reporting
Scope: v1-mandatory

#### Scenario: Deal report includes market context
- **WHEN** a deal report is generated and transaction data exists for the development
- **THEN** each deal entry shows the PSF vs. both listing median and market median, with the number of transactions in the benchmark sample

#### Scenario: Listing detail shows recent transactions
- **WHEN** a listing detail is viewed and transaction data exists for the same development
- **THEN** the detail view includes a "Market Context" section listing recent transactions at that development with contract date, size, price/rent, and PSF

#### Scenario: Fact pack includes market benchmarks
- **WHEN** a fact pack is generated for a requirement
- **THEN** it includes market benchmark PSF per development alongside listing benchmark PSF, with transaction counts

### Requirement: Transaction resolved to canonical property during ingest
The system SHALL resolve transaction project names to canonical properties before persistence.

ID: REQ-transaction-data-025
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction resolved to canonical property during ingest
Scope: v1-mandatory

#### Scenario: Transaction resolved to canonical property during ingest
- **WHEN** a URA sale or rental transaction is normalized
- **THEN** the ingest path resolves the source `project` name to a canonical property before persistence
- **AND** stores the resulting `property_id` on the transaction row

#### Scenario: Transaction remains explicitly unresolved
- **WHEN** a URA transaction cannot be matched to an existing canonical property with sufficient confidence
- **THEN** the system attaches it to an unresolved or newly inferred canonical property
- **AND** the transaction remains queryable for diagnostics and later reconciliation

### Requirement: Property-backed transaction map resolution
The system SHALL use canonical property identity and coordinates as the source of truth for transaction map rendering.

ID: REQ-transaction-data-026
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Property-backed transaction map resolution
Scope: v1-mandatory

#### Scenario: Transaction map query uses canonical property coordinates
- **WHEN** a backend map or heatmap query resolves transactions for display
- **THEN** it joins through canonical `property_id`
- **AND** uses the canonical property coordinates instead of inferring coordinates from listing project-name matches

### Requirement: URA rental contract ingestion
The system SHALL ingest private residential rental contracts from URA `PMI_Resi_Rental` and persist them in the transactions store.

ID: REQ-transaction-data-027
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#URA rental contract ingestion
Scope: v1-mandatory

#### Scenario: Successful rental batch fetch
- **WHEN** the rental transaction pipeline runs
- **THEN** the system fetches all available `PMI_Resi_Rental` batches from the URA Data Service
- **AND** each rental record is normalized and considered for persistence

#### Scenario: Rental normalization
- **WHEN** a URA rental record includes `areaSqm`, `leaseDate`, and `monthlyRent`
- **THEN** the system converts area to square feet, parses lease month-year to contract date, and stores monthly rent in `rent_sgd`
- **AND** computes `psf` as `rent_sgd / size_sqft` when size is available

#### Scenario: Rental persistence shape
- **WHEN** a normalized rental transaction is persisted
- **THEN** `rent_sgd` is populated and `price_sgd` is null

### Requirement: Dataset-scoped URA sync execution
The system SHALL support dataset-scoped URA sync runs for sales, rentals, or both.

ID: REQ-transaction-data-028
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Dataset-scoped URA sync execution
Scope: v1-mandatory

#### Scenario: Sales-only sync
- **WHEN** a sync is executed with dataset scope `sale`
- **THEN** the pipeline fetches and persists only `PMI_Resi_Transaction` records

#### Scenario: Rental-only sync
- **WHEN** a sync is executed with dataset scope `rental`
- **THEN** the pipeline fetches and persists only `PMI_Resi_Rental` records

#### Scenario: Combined sync
- **WHEN** a sync is executed with dataset scope `all`
- **THEN** the pipeline runs sales and rental ingestion in the same operation

### Requirement: HDB public-housing transaction normalization
The system SHALL normalize HDB rental and resale rows into the transaction store with dataset-appropriate monetary semantics.

ID: REQ-transaction-data-029
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#HDB public-housing transaction normalization
Scope: v1-mandatory

#### Scenario: HDB resale row normalization
- **WHEN** an HDB resale row is normalized
- **THEN** `property_type` SHALL be `buy` with `price_sgd` populated from the resale price field
- **AND** HDB context attributes (including town, flat_type, block, street_name, storey_range, and lease metadata when present) SHALL be preserved

#### Scenario: HDB rental row normalization
- **WHEN** an HDB rental row is normalized
- **THEN** `property_type` SHALL be `rent` with `rent_sgd` populated from the monthly rent field

### Requirement: HDB transaction location enrichment
The system SHALL provide deterministic spatial coordinates for HDB transactions when usable address context exists.

ID: REQ-transaction-data-030
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#HDB transaction location enrichment
Scope: v1-mandatory

#### Scenario: Block-level geocode success
- **WHEN** block and street address data can be geocoded
- **THEN** the transaction SHALL store block-level coordinates derived from geocoding

#### Scenario: Block-level geocode unavailable
- **WHEN** block-level geocoding cannot be resolved
- **THEN** the system SHALL apply deterministic town/planning-area centroid fallback coordinates

### Requirement: Segment-aware transaction aggregation
The system SHALL support source or segment-aware transaction filtering so HDB and private-property signals can be isolated.

ID: REQ-transaction-data-031
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Segment-aware transaction aggregation
Scope: v1-mandatory

#### Scenario: Shared aggregate query defaults to combined coverage
- **WHEN** an aggregate or benchmark query does not provide explicit segment/source filtering
- **THEN** calculations SHALL include both HDB-attributed and private-property transaction rows by default

#### Scenario: HDB-only aggregate query
- **WHEN** an aggregate or benchmark query requests the public-housing segment
- **THEN** calculations SHALL include only HDB-attributed transaction rows

### Requirement: Transaction table indexed for size and date filtering
The transactions table SHALL have indexes on `size_sqft` and `contract_date` (individual) to support efficient range queries from the transaction browser.

ID: REQ-transaction-data-032
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Transaction table indexed for size and date filtering
Scope: v1-mandatory

#### Scenario: Transaction range queries use supporting indexes
- **WHEN** transaction browser queries filter by size or contract date ranges
- **THEN** the database can use dedicated indexes on `size_sqft` and `contract_date`
- **AND** range filtering remains efficient as transaction volume grows

### Requirement: Spatial transaction query via property location
The system SHALL support querying transactions by geographic proximity using PostGIS spatial functions on the linked `Property` coordinates.

ID: REQ-transaction-data-033
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Spatial transaction query via property location
Scope: v1-mandatory

#### Scenario: Nearby transactions retrieved
- **WHEN** a spatial transaction query is made with lat, lon, and radius_km
- **THEN** the system returns transactions whose linked `Property` has coordinates within the specified radius
- **AND** distance is computed using `ST_DWithin` on `geography` type for meter-accurate results

#### Scenario: Radius bounded
- **WHEN** a spatial query specifies a radius greater than 5km
- **THEN** the radius is clamped to 5km

### Requirement: Webservice serves exported heatmap datasets
The system SHALL serve pre-exported heatmap dataset files from the webservice as static assets, accessible to the full-mode frontend for client-side aggregation.

ID: REQ-transaction-data-034
Source: [Observed] f1b975a:openspec/specs/transaction-data/spec.md#Webservice serves exported heatmap datasets
Scope: v1-mandatory

#### Scenario: Static file route mounted
- **WHEN** the webservice starts
- **THEN** a static file route is mounted at a path under `/api/` (e.g., `/api/static-export/`)
- **AND** it serves files from the public export output directory

### Requirement: Live heatmap endpoint retained
The `GET /stats/transactions/heatmap` endpoint SHALL remain available only to authenticated/private API consumers and operator parity workflows. Anonymous static-public research SHALL resolve heatmaps exclusively from revisioned published artifacts and SHALL NOT use the live endpoint as a fallback.

ID: REQ-transaction-data-017
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Private API consumer requests a live heatmap
- **WHEN** an authenticated/private client calls `GET /stats/transactions/heatmap`
- **THEN** the endpoint returns a valid heatmap response using the retained API contract

#### Scenario: Operator compares published and live evidence
- **WHEN** an operator runs a parity workflow against a candidate publication
- **THEN** the workflow uses the live endpoint only as a verification reference and does not make it a public runtime dependency

#### Scenario: Static-public heatmap evidence is unavailable
- **WHEN** an anonymous static-public client cannot load a required published heatmap artifact
- **THEN** it exposes the declared degraded or unavailable state and does not call the live endpoint as a fallback

### Requirement: Transaction Evidence Audience Boundary
Official Sale/Rent transaction ingestion, canonical resolution, filtering, spatial queries, and aggregation SHALL provide the primary public price evidence; listing benchmark fallback, deal scoring, and listing-oriented reports SHALL remain private when retained.

ID: REQ-transaction-data-018
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public transaction evidence is published
- **WHEN** Sale or Rent evidence is exported for anonymous research
- **THEN** it derives from canonical transaction/property records with period and provenance metadata rather than live listing fallback

#### Scenario: Retained private listing integration runs
- **WHEN** a private workflow compares a listing with transaction benchmarks
- **THEN** that integration remains outside anonymous public interpretation and vocabulary

### Requirement: Official market regime context remains distinct from property evidence
The system SHALL expose compatible official private price/rental indices, the HDB resale index, and HDB median rent as contextual series distinct from property-level transactions, rents, benchmarks, forecasts, and valuations.

ID: REQ-transaction-data-035
Source: docs/decision-intelligence/metric-contracts.md#Market regime
Scope: v1-mandatory

#### Scenario: Compatible official index movement is shown
- **WHEN** a visitor requests a segment with adjacent compatible quarterly observations
- **THEN** the system reports current value, quarter-over-quarter and year-over-year change when available, source release, base/method caveat, and confidence
- **AND** labels the result as broad market context rather than property price movement

#### Scenario: HDB rent context is shown
- **WHEN** a numeric HDB median rent exists for the requested quarter, town, and flat type
- **THEN** the system reports that segmented median and compatible change when available
- **AND** labels it as an official median rather than an index, asking rent, or valuation

#### Scenario: Series are incompatible
- **WHEN** base, methodology, property type, locality, town, flat type, or period compatibility differs
- **THEN** the system does not compute a cross-series change
- **AND** reports the incompatibility or missing segment explicitly

### Requirement: Market regime formulas are deterministic and caveated
The system SHALL use the signed formula revision for compatible quarter-over-quarter, year-over-year, and display-direction classifications and SHALL preserve source precision without implying forecast certainty.

ID: REQ-transaction-data-036
Source: docs/decision-intelligence/metric-contracts.md#Market regime
Scope: v1-mandatory

#### Scenario: Direction classification is derived
- **WHEN** a compatible percentage change is above `+0.25%`, below `-0.25%`, or within that inclusive band
- **THEN** the display class is respectively `rising`, `falling`, or `broadly_flat`
- **AND** the numeric change and threshold revision remain inspectable
