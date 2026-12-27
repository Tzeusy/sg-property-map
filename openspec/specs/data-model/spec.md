# Data Model

## Purpose

Defines PostgreSQL-first persistence, explicit SQLAlchemy and Alembic database practices, the unified retained-private listing schema, transaction and canonical-property records, run-based history, collector I/O models, and shared mixins for the Property Agent system.

## Requirements

### Requirement: Unified listing schema
The system SHALL store all listings in a unified schema regardless of source portal, using Pydantic for validation and SQLAlchemy for database access. Listings SHALL support both rental and purchase property types.

ID: REQ-data-model-024
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Unified listing schema
Scope: v1-mandatory

#### Scenario: Listing stored with required fields

- **WHEN** a normalized listing is persisted
- **THEN** the `listings` record includes: `id` (PK), `fingerprint` (UNIQUE INDEX), `source_id` (FK to sources), `url`, `project` (INDEX), `address` (nullable), `size_sqft` (nullable), `property_type` (INDEX), `rent_sgd` (nullable), `price_sgd` (nullable), `bedrooms` (nullable), `study` (nullable boolean), `lat` (nullable), `lon` (nullable), `psf` (nullable), `is_complete` (boolean, default false), `first_seen_at`, and `last_seen_at`

#### Scenario: Coordinate columns use short names

- **WHEN** a listing stores geographic coordinates
- **THEN** the columns are named `lat` and `lon` (not `latitude`/`longitude`)

#### Scenario: Rental listing stored

- **WHEN** a rental listing is persisted
- **THEN** the record has `property_type="rent"` and `rent_sgd` populated
- **AND** `price_sgd` is null

#### Scenario: Purchase listing stored

- **WHEN** a purchase listing is persisted
- **THEN** the record has `property_type="buy"` and `price_sgd` populated
- **AND** `rent_sgd` is null

#### Scenario: PSF computed and stored on listing

- **WHEN** a listing has both `size_sqft` and either `rent_sgd` or `price_sgd`
- **THEN** the system computes `psf` (price per square foot) and stores it on the listing record
- **AND** `is_complete` is set to true

#### Scenario: Listing missing size or price/rent

- **WHEN** a listing lacks `size_sqft`, or lacks `rent_sgd` (for rentals) or `price_sgd` (for purchases)
- **THEN** the listing is stored with `is_complete` set to false
- **AND** `psf` remains null
- **AND** the listing is excluded from PSF calculation and deal scoring

#### Scenario: Listing missing bedrooms or study

- **WHEN** a listing lacks bedroom count or study indicator
- **THEN** the listing is stored and marked as "needs verification"
- **AND** the listing remains eligible for PSF calculation if size and price/rent are present

#### Scenario: Listing relationships

- **WHEN** a listing is loaded
- **THEN** it exposes relationships to: `source` (Source), `histories` (list of ListingHistory), `tags` (list of Tag), and `requirement_listings` (list of RequirementListing)

### Requirement: Source portal registry
The system SHALL maintain a `sources` table that defines each data source (portal or government API) with its collection configuration.

ID: REQ-data-model-025
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Source portal registry
Scope: v1-mandatory

#### Scenario: Source stored with configuration

- **WHEN** a source is registered
- **THEN** the `sources` record includes: `id` (PK), `name` (NOT NULL), `type` (NOT NULL, "portal" or "government"), `compliance_mode` (nullable, "api" or "scrape"), `collection_strategy` (NOT NULL), `base_url` (nullable), `rate_limit_rpm` (nullable), and `last_run_at` (nullable)

#### Scenario: Source relationships

- **WHEN** a source is loaded
- **THEN** it exposes relationships to: `runs` (list of Run) and `listings` (list of Listing)

### Requirement: Cross-portal deduplication
The system SHALL deduplicate listings across portals using a stable fingerprint derived from listing attributes.

ID: REQ-data-model-026
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Cross-portal deduplication
Scope: v1-mandatory

#### Scenario: Same listing from same portal

- **WHEN** the same listing URL is seen again from the same portal
- **THEN** the system recognizes it via the within-source fingerprint (hash of source + url) and updates the existing record

#### Scenario: Same listing from two portals

- **WHEN** two listings from different portals describe the same property
- **THEN** the system applies the cross-source fingerprint (hash of normalized project + address + size_sqft + bedrooms) to detect the match
- **AND** links them without creating duplicate records

#### Scenario: Cross-source fuzzy match

- **WHEN** two listings from different portals have similar attributes but different URLs
- **THEN** the system applies fuzzy matching on project name, address, size, and rent/price
- **AND** if confidence exceeds the configured threshold, links them to the same canonical listing record (the earlier-seen listing is retained, the duplicate's source URL is preserved as an alternate source)

### Requirement: Run-based history tracking
The system SHALL snapshot every listing observation per collection run to enable longitudinal tracking.

ID: REQ-data-model-027
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Run-based history tracking
Scope: v1-mandatory

#### Scenario: Run stored with metadata

- **WHEN** a collection run is executed
- **THEN** the `runs` record includes: `id` (PK), `source_id` (FK to sources, NOT NULL), `requirement_id` (FK to requirements, nullable), `started_at` (auto-set), `finished_at` (nullable), `status` (default "pending"), `listing_count` (default 0), and `notes` (nullable)
- **AND** a composite index exists on (`source_id`, `started_at`)

#### Scenario: Run relationships

- **WHEN** a run is loaded
- **THEN** it exposes relationships to: `source` (Source), `requirement` (Requirement, nullable), and `listing_histories` (list of ListingHistory)

#### Scenario: Listing observed in a run

- **WHEN** a listing is seen during a collection run
- **THEN** a `listing_history` record is created with: `id` (PK), `listing_id` (FK to listings), `run_id` (FK to runs), `rent_sgd` (nullable), `price_sgd` (nullable), `size_sqft` (nullable), `status`, and `seen_at` (auto-set)
- **AND** a composite index exists on (`listing_id`, `seen_at`)

#### Scenario: Listing history relationships

- **WHEN** a listing_history record is loaded
- **THEN** it exposes relationships to: `listing` (Listing) and `run` (Run)

#### Scenario: Listing not seen in a run

- **WHEN** a previously tracked listing is not observed in a new run from the same source
- **THEN** the system does not create a new history record for that listing in that run
- **AND** the listing's `last_seen_at` is not updated

### Requirement: Delta detection
The system SHALL detect new listings, price changes, and delistings by comparing the current run against prior snapshots. Deltas SHALL be evaluated in the context of each active requirement.

ID: REQ-data-model-028
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Delta detection
Scope: v1-mandatory

#### Scenario: New listing detected

- **WHEN** a listing fingerprint appears for the first time
- **THEN** the system marks it as "new" in the run output

#### Scenario: New listing matched to requirement

- **WHEN** a newly detected listing matches an active requirement's criteria
- **THEN** the system creates a `requirement_listings` record and flags the match as "new_match" for that requirement

#### Scenario: Price change detected

- **WHEN** a listing's `rent_sgd` (rental) or `price_sgd` (purchase) differs from its most recent `listing_history` record
- **THEN** the system marks it as "price_changed" with the old and new values

#### Scenario: Delisted listing detected

- **WHEN** a listing was seen in the previous run from a source but not in the current run
- **THEN** the system marks it as "delisted" after a configurable grace period (default: 2 consecutive missed runs)

#### Scenario: Delisted listing tracked per requirement

- **WHEN** a listing matched to a requirement is marked as "delisted"
- **THEN** the `requirement_listings` record is updated with a `delisted_at` timestamp
- **AND** the listing appears in the requirement's "delisted" view

### Requirement: User management
The system SHALL store user profiles with optional Telegram integration, using the TimestampMixin for audit timestamps.

ID: REQ-data-model-029
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#User management
Scope: v1-mandatory

#### Scenario: User stored with profile fields

- **WHEN** a user is created
- **THEN** the `users` record includes: `id` (PK), `display_name` (NOT NULL), `email` (nullable), `telegram_user_id` (nullable, UNIQUE INDEX), `created_at` (auto-set), and `updated_at` (auto-updated)

#### Scenario: User relationships

- **WHEN** a user is loaded
- **THEN** it exposes relationships to: `requirements` (list of Requirement) and `tags` (list of Tag)

### Requirement: Search requirements
The system SHALL store user search profiles that define property criteria, alert preferences, and scheduling configuration, using the TimestampMixin for audit timestamps.

ID: REQ-data-model-030
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Search requirements
Scope: v1-mandatory

#### Scenario: Requirement stored with full criteria

- **WHEN** a requirement is created
- **THEN** the `requirements` record includes: `id` (PK), `user_id` (FK to users, NOT NULL), `label` (NOT NULL), `property_type` (NOT NULL), `listing_type` (nullable, default "rent"), `target_areas` (JSON, nullable), `budget_max` (nullable), `budget_currency` (default "SGD"), `bedrooms_min` (nullable), `study_required` (boolean, default false), `priority_criteria` (JSON, nullable), `schedule_cron` (nullable), `alerts_enabled` (boolean, default true), `alert_threshold` (nullable), `is_active` (boolean, default true), `created_at` (auto-set), and `updated_at` (auto-updated)
- **AND** a composite index exists on (`user_id`, `is_active`)

#### Scenario: Requirement relationships

- **WHEN** a requirement is loaded
- **THEN** it exposes relationships to: `user` (User), `runs` (list of Run), and `requirement_listings` (list of RequirementListing)

### Requirement: Requirement-listing scoring
The system SHALL link listings to requirements with scoring metadata to support deal detection and alerting.

ID: REQ-data-model-031
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Requirement-listing scoring
Scope: v1-mandatory

#### Scenario: Requirement-listing stored with scoring fields

- **WHEN** a requirement_listings record is created or updated
- **THEN** it includes: `id` (PK), `requirement_id` (FK to requirements, NOT NULL), `listing_id` (FK to listings, NOT NULL), `matched_at` (auto-set), `score` (nullable), `psf_vs_listing_benchmark_pct` (nullable), `psf_vs_market_benchmark_pct` (nullable), `market_benchmark_psf` (nullable), `market_benchmark_txn_count` (nullable integer), `is_deal` (boolean, default false), `alerted_at` (nullable), and `delisted_at` (nullable)
- **AND** a composite index exists on (`requirement_id`, `listing_id`)

#### Scenario: Requirement-listing relationships

- **WHEN** a requirement_listings record is loaded
- **THEN** it exposes relationships to: `requirement` (Requirement) and `listing` (Listing)

### Requirement: User-scoped tags
The system SHALL scope tags and notes to individual users so that one user's annotations do not affect another user's views.

ID: REQ-data-model-032
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#User-scoped tags
Scope: v1-mandatory

#### Scenario: Tag stored with fields

- **WHEN** a user creates a tag on a listing
- **THEN** the `tags` record includes: `id` (PK), `user_id` (FK to users, NOT NULL), `listing_id` (FK to listings, NOT NULL), `tag` (NOT NULL), `note` (nullable), and `created_at` (auto-set)

#### Scenario: Tag relationships

- **WHEN** a tag is loaded
- **THEN** it exposes relationships to: `user` (User) and `listing` (Listing)

#### Scenario: User shortlists a listing

- **WHEN** a user tags a listing as "shortlisted"
- **THEN** a tag record is created with the `user_id`, `listing_id`, `tag="shortlisted"`, and optional `note`
- **AND** the tag is visible only within that user's views

#### Scenario: User ignores a listing

- **WHEN** a user tags a listing as "ignored"
- **THEN** a tag record is created with the `user_id`, `listing_id`, `tag="ignored"`, and optional `note`
- **AND** the listing is hidden from that user's default views but accessible via an "Ignored" filter
- **AND** the tag does not affect other users' views of the same listing

#### Scenario: User adds a note

- **WHEN** a user adds a note to a listing
- **THEN** the note is saved with `user_id` scope and displayed alongside the listing in that user's detail views

### Requirement: Geocode cache
The system SHALL cache geocoding results to minimize external API calls, using the TimestampMixin for audit timestamps.

ID: REQ-data-model-033
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Geocode cache
Scope: v1-mandatory

#### Scenario: Geocode cache stored with fields

- **WHEN** a geocode_cache record is created or updated
- **THEN** it includes: `id` (PK), `lookup_key` (UNIQUE INDEX, NOT NULL), `project` (nullable), `address` (nullable), `lat` (NOT NULL), `lon` (NOT NULL), `provider` (NOT NULL), `confidence` (nullable), `resolved_at` (auto-set), `created_at` (auto-set), and `updated_at` (auto-updated)

### Requirement: URA transaction records
The system SHALL store URA transaction records for market benchmarking with PSF analysis.

ID: REQ-data-model-034
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#URA transaction records
Scope: v1-mandatory

#### Scenario: Transaction stored with market data

- **WHEN** a transaction record is persisted
- **THEN** the `transactions` record includes: `id` (PK), `project` (NOT NULL), `address` (nullable), `size_sqft` (nullable), `property_type` (NOT NULL), `price_sgd` (nullable), `rent_sgd` (nullable), `psf` (nullable), `contract_date` (nullable), `tenure` (nullable), `floor_level` (nullable), `district` (nullable), `source` (NOT NULL, default "URA"), `lease_commence_year` (SmallInteger, nullable), `lease_total_years` (SmallInteger, nullable), and `fetched_at` (auto-set)
- **AND** a composite index exists on (`project`, `property_type`, `contract_date`)

### Requirement: Canonical property catalog
The system SHALL maintain a `properties` table of canonical property (building/development) records that serve as the stable identity layer for listings and transactions.

ID: REQ-data-model-035
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Canonical property catalog
Scope: v1-mandatory

#### Scenario: Property stored with identity and tenure fields

- **WHEN** a canonical property is created or updated
- **THEN** the `properties` record includes: `id` (PK), `canonical_name` (NOT NULL), `normalized_name_key` (UNIQUE, NOT NULL), `address` (nullable), `district` (nullable), `lat` (nullable), `lon` (nullable), `tenure` (nullable), `lease_commence_year` (SmallInteger, nullable), `lease_total_years` (SmallInteger, nullable), `property_class` (nullable), `resolution_status` (NOT NULL), `coordinate_source` (nullable), `primary_source` (NOT NULL), `geocode_status` (NOT NULL, default "pending"), and geocoding failure/retry tracking columns

#### Scenario: Tenure promoted from transactions

- **WHEN** URA or HDB transaction data is ingested for a property whose `tenure` is null
- **THEN** the system promotes the transaction's tenure string, lease_commence_year, and lease_total_years to the canonical property record
- **AND** existing tenure values are preserved (first-writer wins)

#### Scenario: Property relationships

- **WHEN** a property is loaded
- **THEN** it exposes relationships to: `aliases` (list of PropertyAlias), `listings` (list of Listing), and `transactions` (list of Transaction)

### Requirement: LLM usage auditing
The system SHALL track all LLM API calls with token counts, cost estimates, and operational context.

ID: REQ-data-model-036
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#LLM usage auditing
Scope: v1-mandatory

#### Scenario: LLM usage stored with audit fields

- **WHEN** an LLM API call is recorded
- **THEN** the `llm_usage` record includes: `id` (PK), `created_at` (INDEX, auto-set), `model` (INDEX, NOT NULL), `user_id` (INDEX, FK to users, nullable), `environment` (INDEX, NOT NULL), `tokens_in` (NOT NULL), `tokens_out` (NOT NULL), `estimated_price_usd` (nullable), and `operation` (nullable)

#### Scenario: LLM usage relationships

- **WHEN** an llm_usage record is loaded
- **THEN** it exposes a relationship to: `user` (User, nullable)

### Requirement: Notification delivery tracking
The system SHALL persist notification delivery records to track the status of pipeline-generated alerts and summaries, using the TimestampMixin for audit timestamps.

ID: REQ-data-model-037
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Notification delivery tracking
Scope: v1-mandatory

#### Scenario: Notification stored with delivery fields

- **WHEN** a notification is created
- **THEN** the `notifications` record includes: `id` (PK), `requirement_id` (INDEX, FK to requirements, nullable), `channel` (INDEX, NOT NULL), `payload_json` (JSON, nullable), `status` (INDEX, NOT NULL, default "pending"), `error` (Text, nullable), `pipeline_run_id` (nullable), `created_at` (auto-set), and `updated_at` (auto-updated)

#### Scenario: Notification channel values

- **WHEN** a notification channel is set
- **THEN** the value is one of: `"telegram"` (active), `"email"` (reserved), or `"webhook"` (reserved)

#### Scenario: Notification status lifecycle

- **WHEN** a notification is created
- **THEN** it starts with `status="pending"`
- **AND** transitions to `"sent"` on successful delivery or `"failed"` on error (with the `error` field populated)

#### Scenario: Notification relationships

- **WHEN** a notification is loaded
- **THEN** it exposes a relationship to: `requirement` (Requirement, nullable)

### Requirement: Report persistence
The system SHALL persist generated daily summary reports per requirement, using the TimestampMixin for audit timestamps.

ID: REQ-data-model-038
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Report persistence
Scope: v1-mandatory

#### Scenario: Report stored with summary fields

- **WHEN** a report is generated
- **THEN** the `reports` record includes: `id` (PK), `requirement_id` (FK to requirements, NOT NULL), `summary_text` (Text, nullable), `deal_count` (integer, default 0), `top_deals_json` (JSON, nullable), `pipeline_run_id` (nullable), `created_at` (auto-set), and `updated_at` (auto-updated)

#### Scenario: Report relationships

- **WHEN** a report is loaded
- **THEN** it exposes a relationship to: `requirement` (Requirement)

### Requirement: TimestampMixin
The system SHALL provide a reusable mixin that adds audit timestamps to any ORM model.

ID: REQ-data-model-039
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#TimestampMixin
Scope: v1-mandatory

#### Scenario: TimestampMixin applied

- **WHEN** an ORM model inherits from `TimestampMixin`
- **THEN** it gains two columns: `created_at` (DateTime, NOT NULL, auto-set to UTC on insert) and `updated_at` (DateTime, NOT NULL, auto-set to UTC on insert and auto-updated to UTC on every change)

#### Scenario: Models using TimestampMixin

- **WHEN** the schema is initialized
- **THEN** the following tables include TimestampMixin columns: `users`, `requirements`, `geocode_cache`, `notifications`, and `reports`

### Requirement: Collector I/O Pydantic models
The system SHALL define Pydantic models for the collector pipeline's input/output contracts, separate from the ORM layer.

ID: REQ-data-model-040
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Collector I/O Pydantic models
Scope: v1-mandatory

#### Scenario: CollectorInput defines collection parameters

- **WHEN** a collector is invoked
- **THEN** it receives a `CollectorInput` with: `source_name` (str), `source_base_url` (str), `collection_strategy` (str), `rate_limit_rpm` (int, nullable), `listing_type` (str, nullable), `property_type` (str, nullable), `search_area` (str, nullable), and `developments` (list of str, default empty)
- **AND** a computed `search_terms` property returns `developments` if non-empty, otherwise falls back to `[search_area]`, otherwise returns an empty list

#### Scenario: RawListing captures portal-specific data

- **WHEN** a raw listing is extracted from a portal
- **THEN** it is represented as a `RawListing` with: `source_name` (str), `source_url` (str), `raw_data` (dict), and `fetched_at` (datetime)

#### Scenario: NormalizedListing conforms to unified schema

- **WHEN** a raw listing is normalized
- **THEN** it is represented as a `NormalizedListing` with: `fingerprint` (str), `source_name` (str), `url` (str), `project` (str), `address` (str), `size_sqft` (float, nullable), `property_type` (str), `rent_sgd` (float, nullable), `price_sgd` (float, nullable), `bedrooms` (int, nullable), `study` (bool, nullable), `lat` (float, nullable), `lon` (float, nullable), and `fetched_at` (datetime)

#### Scenario: CollectorOutput summarizes a collection run

- **WHEN** a collector completes
- **THEN** it returns a `CollectorOutput` with: `source_name` (str), `listings` (list of NormalizedListing), `raw_count` (int), `normalized_count` (int), `errors` (list of str, default empty), and `duration_seconds` (float)

### Requirement: Core database schema
The system SHALL implement the following tables: `sources`, `runs`, `listings`, `listing_history`, `tags`, `users`, `requirements`, `requirement_listings`, `transactions`, `geocode_cache`, `llm_usage`, `notifications`, and `reports`.

ID: REQ-data-model-041
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Core database schema
Scope: v1-mandatory

#### Scenario: Schema tables exist

- **WHEN** the database is initialized
- **THEN** all thirteen tables (`sources`, `runs`, `listings`, `listing_history`, `tags`, `users`, `requirements`, `requirement_listings`, `transactions`, `geocode_cache`, `llm_usage`, `notifications`, `reports`) are created with appropriate foreign key relationships
- **AND** the following indexes exist:
  - `listings`: `ix_listings_fingerprint` (unique), `ix_listings_project`, `ix_listings_property_type`
  - `listing_history`: `ix_listing_history_listing_id_seen_at`
  - `runs`: `ix_runs_source_id_started_at`
  - `users`: `ix_users_telegram_user_id` (unique)
  - `requirements`: `ix_requirements_user_id_is_active`
  - `requirement_listings`: `ix_requirement_listings_requirement_id_listing_id`
  - `transactions`: `ix_transactions_project_property_type_contract_date`
  - `geocode_cache`: `ix_geocode_cache_lookup_key` (unique)
  - `llm_usage`: `ix_llm_usage_created_at`, `ix_llm_usage_model`, `ix_llm_usage_user_id`, `ix_llm_usage_environment`
  - `notifications`: `ix_notifications_requirement_id`, `ix_notifications_channel`, `ix_notifications_status`

#### Scenario: Entity relationship map

- **WHEN** the schema is queried for relationships
- **THEN** the following foreign key graph holds:
  - `users` --> `requirements`, `tags`, `llm_usage`
  - `requirements` --> `runs`, `requirement_listings`, `notifications`, `reports`
  - `listings` --> `listing_history`, `tags`, `requirement_listings` (via `source_id` --> `sources`)
  - `sources` --> `runs`, `listings`
  - `runs` --> `listing_history`
  - `geocode_cache`, `transactions`: standalone (no foreign keys)

### Requirement: PostgreSQL-first database access and migrations
The system SHALL use PostgreSQL as its durable database, SQLAlchemy async sessions with the asyncpg dialect for runtime access, and explicit Alembic migrations for schema evolution. Models, queries, and migrations MAY use PostgreSQL and PostGIS features where the data contract requires them; SQLite compatibility is not guaranteed. Dedicated tables whose names begin with `change_atlas_` SHALL use PostgreSQL/PostGIS range, geometry, GiST, and exclusion-constraint features required by the adopted bitemporal Atlas contract.

ID: REQ-data-model-042
Source: about/heart-and-soul/vision.md#Non-Negotiable Rules; [Observed] src/main/db/session.py; [Observed] src/main/db/init.py; [Observed] src/main/alembic/env.py; openspec/changes/archive/2026-12-27-add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Runtime opens PostgreSQL sessions
- **WHEN** a runtime role creates its database engine and session factory
- **THEN** it uses the configured PostgreSQL async URL and SQLAlchemy `AsyncSession`
- **AND** the default runtime URL uses the `postgresql+asyncpg` dialect

#### Scenario: Schema changes use explicit migrations
- **WHEN** the application initializes or an operator upgrades the schema
- **THEN** Alembic applies the checked-in migration history against PostgreSQL
- **AND** schema changes remain explicit and reviewable rather than relying on SQLite compatibility behavior

#### Scenario: PostgreSQL-specific contracts stay explicit
- **WHEN** a model, query, index, constraint, or migration requires PostgreSQL, PostGIS, or extension-backed behavior
- **THEN** it may use the corresponding SQLAlchemy dialect type, SQL expression, Alembic operation, or explicit PostgreSQL statement
- **AND** it is verified against PostgreSQL without adding a SQLite fallback path

#### Scenario: Atlas persistence uses its required database features
- **WHEN** a Change Atlas migration or query is written
- **THEN** its dedicated `change_atlas_*` tables use PostgreSQL `TSTZRANGE` and `DATERANGE`, PostGIS geometry in EPSG:4326, GiST indexes, and `btree_gist` exclusion constraints where required by the accepted contract
- **AND** shared and non-Atlas tables remain PostgreSQL-first without a separate SQLite compatibility guarantee

#### Scenario: Atlas history remains independently reversible
- **WHEN** the Atlas migration is upgraded from its parent, downgraded to its parent, and upgraded again against disposable PostgreSQL/PostGIS
- **THEN** all dedicated Atlas tables, checks, foreign keys, range indexes, spatial indexes, and exclusion constraints are created, removed, and recreated coherently
- **AND** shared PostGIS and `btree_gist` extensions remain installed on downgrade

### Requirement: Amenity catalog persistence model
The system SHALL persist canonical amenity entities with typed facility taxonomy and source traceability.

ID: REQ-data-model-043
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Amenity catalog persistence model
Scope: v1-mandatory

#### Scenario: Amenity entity is created
- **WHEN** an amenity record is normalized for persistence
- **THEN** the data model stores canonical identity, typed classification, coordinates, lifecycle status, and validity window fields
- **AND** the model stores one-to-many source mapping rows for upstream references

#### Scenario: Amenity type taxonomy is enforced
- **WHEN** a persisted amenity references a facility type
- **THEN** the facility type resolves to a controlled taxonomy table
- **AND** invalid or unknown facility types are rejected at validation time

### Requirement: Transit overlay persistence model
The system SHALL persist train overlay entities for lines, stations, and geometric segments.

ID: REQ-data-model-044
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Transit overlay persistence model
Scope: v1-mandatory

#### Scenario: Overlay line geometry is persisted
- **WHEN** a rail line is ingested
- **THEN** one line entity and one or more geometry segment entities are stored
- **AND** each segment carries `effective_from`, `effective_to`, and lifecycle status for as-of filtering

#### Scenario: Station-line associations are persisted
- **WHEN** station metadata is ingested
- **THEN** station records are linked to line entities through a junction model
- **AND** each association supports interchange stations with multiple active lines

### Requirement: Temporal validity query support
The system SHALL support efficient as-of queries across amenities and transit overlays.

ID: REQ-data-model-045
Source: [Observed] f1b975a:openspec/specs/data-model/spec.md#Temporal validity query support
Scope: v1-mandatory

#### Scenario: As-of lookup uses temporal indexes
- **WHEN** amenities or overlay entities are queried with an `as_of` date
- **THEN** the query uses indexes covering validity window and status fields

### Requirement: Public Analytical Record Boundary
The data model SHALL treat transaction, canonical-property, geodata, and provenance records as publishable analytical inputs; publication and operational records SHALL remain durable operator control state, while listing, requirement, tag, report, notification, credential, and authenticated-user records stay outside anonymous public state.

ID: REQ-data-model-023
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public evidence is exported
- **WHEN** a dataset is selected for anonymous public publication
- **THEN** its durable inputs are analytical records with traceable provenance rather than live listings or private user state

#### Scenario: Anonymous research state changes
- **WHEN** a visitor changes priorities, comparison context, or saved research
- **THEN** no user, requirement, favorite, tag, or profile record is created or updated in PostgreSQL

### Requirement: Change Atlas bitemporal persistence graph
The system SHALL persist immutable source releases separately from fetch observations, stable events separately from their bitemporal versions, and multi-source event-version lineage in a relational association table. It SHALL preserve milestones, inter-event relationships, point/line/polygon geometry versions, and polygon-only planning-parcel versions in dedicated Atlas tables.

ID: REQ-data-model-046
Source: openspec/changes/archive/2026-12-27-add-singapore-change-atlas/design.md Decisions 2 and 7
Scope: v1-mandatory

#### Scenario: One release is observed repeatedly
- **WHEN** identical accepted source bytes are fetched more than once
- **THEN** one content-addressed source release is linked to multiple fetch observations
- **AND** each observation retains its own retrieval outcome and time
- **AND** releases retain official release identity, retention/storage mode, source schema and adapter revisions, content fingerprint, byte/media/artifact metadata, and supported publication/effective dates
- **AND** observations retain a durable key, requested and final URLs, response status and bytes, validators, and coherent failure diagnostics
- **AND** successful observations require a `2xx` response, not-modified observations require `304`, and failures require diagnostics while permitting an absent response status
- **AND** source releases and fetch observations are append-only evidence whose rows reject update and deletion after insertion

#### Scenario: An event version combines accepted sources
- **WHEN** multiple accepted releases support one canonical event version
- **THEN** each release is linked through `change_atlas_event_version_sources`
- **AND** every link identifies a successful or not-modified fetch observation for that same source and release
- **AND** persistence-ready source-link DTOs require the resolved aware evidence observation time so application validation can enforce evidence chronology
- **AND** every linked observation occurred no later than acceptance and the beginning of the knowledge period
- **AND** every evidence locator is a non-empty object, using `{"scope":"whole_release"}` when the complete release is the evidence
- **AND** an accepted or review-not-required version cannot commit without at least one such link
- **AND** concurrent acceptance, source-link, geometry, and parent-version writes serialize on sorted event-version advisory locks before deferred lineage and chronology validation
- **AND** source lineage is not represented only by an unvalidated JSON list
- **AND** accepted event facts and their existing source links reject insertion, update, and deletion
- **AND** accepted parent versions reject milestone and relationship insertion, update, reassignment, and deletion
- **AND** accepted geometry rejects update and deletion
- **AND** only the upper bound of an open knowledge or public-activation period may be closed in place; corrected facts require a successor version

#### Scenario: Event facts retain ownership and source wording
- **WHEN** an Atlas event version is stored
- **THEN** it retains owner code and name, structured limitations, and non-empty raw source status wording
- **AND** commitment, lifecycle taxonomy, capacity, and capacity unit remain independently represented

#### Scenario: A version supersedes prior state
- **WHEN** an event version identifies a superseded version
- **THEN** the referenced version belongs to the same stable event
- **AND** a version cannot supersede itself
- **AND** the referenced version has a lower version number
- **AND** event-version identity and order fields are immutable after insertion, so revisions create new rows instead of rewriting `id`, stable event, version number, or supersession lineage
- **AND** accepted or review-not-required historical versions cannot be de-accepted, substantively rewritten, or deleted
- **AND** an accepted version's knowledge lower bound is immutable and its open upper bound may close once; public activation may be added once after acceptance and its lower bound remains immutable while its open upper bound may close once
- **AND** canonical creation stages a nonaccepted version, inserts all source links, milestones, relationships, and geometry lineage, and then accepts the version in the same transaction so deferred validation observes a complete graph
- **AND** once a parent is accepted or review-not-required, source lineage rejects insertion, reassignment, and deletion even after a no-op parent update or permitted temporal-range closure
- **AND** once a parent is accepted or review-not-required, new geometry lineage cannot be appended; concurrent geometry insertion and parent acceptance serialize on the parent row so geometry-first ordering completes before acceptance and acceptance-first ordering rejects the late insert
- **AND** inserting an initially accepted parent before its source links is invalid ordering and those later links are rejected
- **AND** a later deterministic release whose normalized event is unchanged leaves the accepted version and its sealed source links untouched, while a changed event stages a successor with the new release lineage
- **AND** source-link mutation locks affected parent rows in stable order before checking acceptance, so concurrent acceptance and lineage mutation serialize without reopening accepted lineage
- **AND** milestone and relationship mutation locks old and new parent rows in stable order before checking acceptance, so acceptance-first child writes wait then reject while child-first acceptance waits then commits after the child without deadlock
- **AND** the same-event foreign key is checked immediately and concurrent invalid target mutation fails without inverse row/advisory lock ordering

#### Scenario: Spatial truth preserves geometry family
- **WHEN** an event version has supported point, line, or polygon evidence
- **THEN** its GeoJSON-facing geometry family agrees with the stored EPSG:4326 PostGIS geometry family
- **AND** application geometry is finite, two-dimensional, bounded to WGS84, and structurally valid GeoJSON
- **AND** stored geometry is non-empty, two-dimensional, valid, bounded to WGS84, and planning-parcel polygons are valid
- **AND** each geometry identifies its exact linked source release and fetch observation, evidence locator, plan version, source CRS EPSG code, method, precision, confidence, and review chronology
- **AND** approved geometry evidence is observed no later than review, review-not-required geometry evidence is observed no later than acceptance, and neither observation postdates geometry knowledge
- **AND** an accepted geometry's knowledge begins no earlier than its own acceptance or its parent event-version knowledge
- **AND** a non-spatial event version declares `non_spatial` and has no geometry row
- **AND** planning-parcel versions accept only polygon or multipolygon geometry and retain equivalent source observation, CRS, method, precision, confidence, and evidence provenance
- **AND** a planning parcel's observation does not postdate its knowledge, and public activation when present does not precede that knowledge
- **AND** accepted or review-not-required geometry rows for the same event version and role cannot have overlapping knowledge periods while unaccepted proposals may overlap

#### Scenario: Independent time boundaries are queried
- **WHEN** Atlas state is queried as known, effective in the source world, or publicly active at a historical instant
- **THEN** knowledge, effective, and public-activation ranges are independently queryable
- **AND** accepted knowledge begins no earlier than acceptance
- **AND** public activation, when present, begins no earlier than both acceptance and knowledge
- **AND** bounded event and milestone delivery periods have finite lower and upper bounds
- **AND** retrieval observations and source publication time remain separate evidence timestamps
- **AND** GiST indexes support geometry effective-time plus planning-parcel effective-time and public-activation as-of predicates in addition to knowledge-time and spatial predicates
