# Data Model — Entity-Relationship Diagram

This document provides a reference view of the PostgreSQL schema (`src/main/models/`,
managed via Alembic migrations in `src/main/alembic/`), including table columns, foreign
key relationships, and YAML configuration registries.

> **Active static-map pipeline vs. legacy migration-parity tables:** The active
> `Tzeusy/sg-property-map` pipeline (`scripts/refresh_and_publish.sh`) is a pure offline
> static-map system that reads and writes **only** the official URA, HDB, OneMap, LTA
> DataMall, data.gov.sg, Wikipedia, and OpenStreetMap/Protomaps tables (`transactions`,
> `canonical_properties`, `geocode_cache`, `geo_*` amenity/transit/road/accessibility
> tables, and static-export metadata). Legacy portal/listing, user/requirement/alert/tag,
> LLM audit, and Change Atlas tables remain in the schema **solely for Alembic migration
> history parity**; there is no live portal scraper, Telegram bot, APScheduler process, or
> user-account server in this repository. For the active data flow, see
> [`about/lay-and-land/data-flow.md`](../about/lay-and-land/data-flow.md).

---

## ER Diagram (Mermaid)

```mermaid
erDiagram
    %% ===================================================================
    %% DATABASE TABLES (SQLAlchemy ORM models)
    %% ===================================================================

    users {
        int id PK
        string display_name
        string email "nullable"
        string telegram_user_id "nullable, unique index"
        datetime created_at
        datetime updated_at
    }

    requirements {
        int id PK
        int user_id FK
        string label
        string property_type
        string listing_type "nullable, default rent"
        json target_areas "nullable, list of canonical area names"
        float budget_max "nullable"
        string budget_currency "default SGD"
        int bedrooms_min "nullable"
        bool study_required "default false"
        json priority_criteria "nullable"
        string schedule_cron "nullable"
        bool alerts_enabled "default true"
        float alert_threshold "nullable"
        bool is_active "default true"
        datetime created_at
        datetime updated_at
    }

    sources {
        int id PK
        string name
        string type "portal or government"
        string compliance_mode "nullable, api or scrape"
        string collection_strategy "http, playwright, llm_search"
        string base_url "nullable"
        int rate_limit_rpm "nullable"
        datetime last_run_at "nullable"
    }

    runs {
        int id PK
        int source_id FK
        int requirement_id FK "nullable"
        datetime started_at
        datetime finished_at "nullable"
        string status "default pending"
        int listing_count "default 0"
        string notes "nullable"
    }

    listings {
        int id PK
        string fingerprint "unique index"
        int source_id FK
        string url
        string project
        string address "nullable"
        float size_sqft "nullable"
        string property_type
        float rent_sgd "nullable"
        float price_sgd "nullable"
        int bedrooms "nullable"
        bool study "nullable"
        float lat "nullable"
        float lon "nullable"
        float psf "nullable, computed"
        bool is_complete "default false"
        datetime first_seen_at
        datetime last_seen_at
    }

    listing_history {
        int id PK
        int listing_id FK
        int run_id FK
        float rent_sgd "nullable"
        float price_sgd "nullable"
        float size_sqft "nullable"
        string status
        datetime seen_at
    }

    requirement_listings {
        int id PK
        int requirement_id FK
        int listing_id FK
        datetime matched_at
        float score "nullable"
        float psf_vs_listing_benchmark_pct "nullable"
        float psf_vs_market_benchmark_pct "nullable"
        float market_benchmark_psf "nullable"
        int market_benchmark_txn_count "nullable"
        bool is_deal "default false"
        datetime alerted_at "nullable"
        datetime delisted_at "nullable"
    }

    tags {
        int id PK
        int user_id FK
        int listing_id FK
        string tag
        string note "nullable"
        datetime created_at
    }

    transactions {
        int id PK
        string project
        string address "nullable"
        float size_sqft "nullable"
        string property_type
        float price_sgd "nullable"
        float rent_sgd "nullable"
        float psf "nullable"
        datetime contract_date "nullable"
        string tenure "nullable"
        string floor_level "nullable"
        string district "nullable"
        string source "default URA"
        datetime fetched_at
    }

    geocode_cache {
        int id PK
        string lookup_key "unique index"
        string project "nullable"
        string address "nullable"
        float lat
        float lon
        string provider "registry, onemap, nominatim"
        float confidence "nullable"
        datetime resolved_at
        datetime created_at
        datetime updated_at
    }

    llm_usage {
        int id PK
        datetime created_at
        string model
        int user_id FK "nullable"
        string environment
        int tokens_in
        int tokens_out
        float estimated_price_usd "nullable"
        string operation "nullable"
    }

    %% ===================================================================
    %% NON-DATABASE ENTITIES (YAML configuration registries)
    %% ===================================================================

    shortlist_registry {
        string canonical "development name"
        list aliases "alternative portal names"
        string address "with postal code"
        float lat "from coordinates"
        float lon "from coordinates"
    }

    scoring_config {
        float deal_threshold_pct "default -10"
        int rolling_median_days "default 90"
        int min_txn_count "default 5"
        float listing_median_weight "default 0.4"
        float market_ura_weight "default 0.6"
        json psf_range "rental and sale min/max"
        json grade_thresholds "strong_deal, deal, fair, above"
    }

    %% ===================================================================
    %% RELATIONSHIPS
    %% ===================================================================

    %% Core ownership chain
    users ||--o{ requirements : "owns"
    users ||--o{ tags : "applies"

    %% Collection pipeline
    sources ||--o{ runs : "produces"
    sources ||--o{ listings : "discovers"
    requirements ||--o{ runs : "triggers (optional)"

    %% Longitudinal tracking
    runs ||--o{ listing_history : "records"
    listings ||--o{ listing_history : "tracked in"

    %% Deal scoring
    requirements ||--o{ requirement_listings : "evaluated against"
    listings ||--o{ requirement_listings : "scored for"

    %% Tagging
    listings ||--o{ tags : "labeled with"

    %% LLM usage audit
    users ||--o{ llm_usage : "incurs (optional)"

    %% Non-DB entity relationships (logical, not FK)
    shortlist_registry ||--o{ listings : "matches project name"
    shortlist_registry ||--o{ geocode_cache : "provides tier-1 coordinates"
    shortlist_registry ||--o{ requirements : "referenced by target_areas"
    scoring_config ||--o{ requirement_listings : "parameterises scoring"
    transactions ||--o{ requirement_listings : "benchmarks via market PSF"
```

---

## Narrative Description

### 1. Users

**Table**: `users` | **Model**: `User` | **Mixin**: `TimestampMixin`

Users represent both human operators (via Telegram) and system accounts. Each
user is identified by an auto-increment `id` and optionally linked to Telegram
via `telegram_user_id` (unique index).

**Relationships**:
- A user **owns** zero or more `requirements` (search profiles).
- A user **applies** zero or more `tags` to listings.
- A user may **incur** zero or more `llm_usage` audit records (nullable FK).

---

### 2. Requirements

**Table**: `requirements` | **Model**: `Requirement` | **Mixin**: `TimestampMixin`

A requirement is a user's search profile specifying what property listings they
want to track. It defines constraints such as property type, listing type
(rent/sale), target area, specific developments to watch, budget ceiling,
minimum bedrooms, study room preference, and alerting configuration.

**Key columns**:
- `target_areas` (JSON) -- a list of canonical area names from
  the registry. The curator agent uses this to filter listings via the
  `ShortlistMatchingService`.
- `priority_criteria` (JSON) -- optional user-defined weighting for deal
  scoring.
- `schedule_cron` -- APScheduler cron expression controlling when the
  pipeline runs for this requirement.
- `alert_threshold` -- per-requirement override for the deal threshold
  percentage (defaults to `scoring_config.deal_threshold_pct` when null).

**Relationships**:
- Each requirement **belongs to** exactly one `user` (via `user_id` FK).
- Each requirement can **trigger** zero or more `runs` (via `requirement_id`
  FK on runs). The `RunCoordinator` deduplicates portal fetches so that
  multiple requirements sharing the same source reuse a single run within a
  30-minute window.
- Each requirement is **evaluated against** zero or more `requirement_listings`
  (the join table that pairs requirements with matched listings).

---

### 3. Sources

**Table**: `sources` | **Model**: `Source`

Sources register upstream data providers seeded from `config/sources.yaml`.
In the active static-map pipeline, only official government and open-data sources
(URA, HDB/data.gov.sg, OneMap, LTA DataMall) are exercised; legacy commercial-portal
columns (`portal`, `scrape`, `playwright`, `llm_search`) remain solely for schema and
Alembic migration parity.

**Key columns**:
- `type` -- `portal` (commercial listing sites) or `government` (URA
  transaction API).
- `compliance_mode` -- `api` (official API access) or `scrape` (HTML
  scraping with rate limits).
- `collection_strategy` -- `http` (direct httpx), `playwright` (browser
  automation), or `llm_search` (LLM-assisted extraction).
- `rate_limit_rpm` -- maximum requests per minute for compliance.

**Relationships**:
- A source **produces** zero or more `runs` (scrape attempts).
- A source **discovers** zero or more `listings` (via `source_id` FK on
  listings).

---

### 4. Runs

**Table**: `runs` | **Model**: `Run`

A run represents a single data collection attempt from a source, optionally
scoped to a specific requirement. The `RunCoordinator` creates runs and tracks
their lifecycle (pending, running, completed, failed).

**Key columns**:
- `source_id` (FK, required) -- which portal was scraped.
- `requirement_id` (FK, nullable) -- which requirement triggered this run,
  or null for ad-hoc/system runs.
- `status` -- lifecycle state: `pending`, `running`, `completed`, `failed`.
- `listing_count` -- number of listings discovered in this run.

**Relationships**:
- Each run **belongs to** exactly one `source`.
- Each run **optionally belongs to** one `requirement`.
- Each run **records** zero or more `listing_history` entries (which listings
  were seen during this run, at what prices).

---

### 5. Listings

**Table**: `listings` | **Model**: `Listing`

Listings are the core entity -- deduplicated property listings from any portal.
Each listing has a stable `fingerprint` (unique index) used for deduplication
across runs and sources.

**Key columns**:
- `fingerprint` -- content hash for dedup (unique index).
- `source_id` (FK) -- which source originally discovered this listing.
- `project` -- development/project name (matched against the shortlist
  registry).
- `size_sqft`, `rent_sgd`, `price_sgd` -- used for PSF computation.
- `psf` -- computed price per square foot (`rent_sgd / size_sqft` for
  rentals, `price_sgd / size_sqft` for sales). Null until computed by the
  PSF service.
- `is_complete` -- true when the listing has sufficient data for PSF
  computation (size + rent or price).
- `lat`, `lon` -- geocoded coordinates, enriched by the GeocodingService.
- `first_seen_at`, `last_seen_at` -- temporal tracking for delta detection.

**Relationships**:
- Each listing **belongs to** exactly one `source`.
- Each listing is **tracked in** zero or more `listing_history` records
  (longitudinal price/status snapshots).
- Each listing is **scored for** zero or more `requirement_listings` (one
  per requirement it matches).
- Each listing is **labeled with** zero or more `tags`.

**Listings API canonical fields** (`/api/listings`, `/api/listings/{id}`,
`/api/listings/export`):
- `source_id` + `source_name` expose the stable source identity directly from
  `sources.id` / `sources.name` (UI must not infer source from listing URL host).
- `listing_side` is the canonical rent/buy indicator derived from persisted
  pricing columns: `rent` when `rent_sgd` is present, `buy` when `price_sgd` is
  present, otherwise `unknown`.

---

### 6. Listing History

**Table**: `listing_history` | **Model**: `ListingHistory`

This is the longitudinal tracking table. Every time a listing is observed in a
run, a history record is created capturing the listing's price and status at
that point in time. This enables delta detection (new listings, delistings,
price changes).

**Key columns**:
- `listing_id` (FK) -- which listing was observed.
- `run_id` (FK) -- which run observed it.
- `rent_sgd`, `price_sgd`, `size_sqft` -- snapshot of values at observation
  time.
- `status` -- listing status at observation time (e.g., `active`, `delisted`).
- `seen_at` -- timestamp of observation.

**Relationships**:
- Each history record **belongs to** exactly one `listing` and one `run`.
- This forms a many-to-many bridge between `listings` and `runs`.

---

### 7. Requirement Listings (Deals)

**Table**: `requirement_listings` | **Model**: `RequirementListing`

This is the deal scoring join table. When the curator agent matches a listing
to a requirement, a `RequirementListing` row is created. The analyst agent then
scores it with PSF benchmarks and assigns a deal grade.

**Key columns**:
- `requirement_id` (FK) + `listing_id` (FK) -- the match pair (composite
  index).
- `score` -- blended deal score (weighted combination of listing median and
  market benchmark deviations).
- `psf_vs_listing_benchmark_pct` -- percentage deviation of the listing's
  PSF from the rolling median PSF of active listings for the same
  project/type.
- `psf_vs_market_benchmark_pct` -- percentage deviation from the URA
  transaction median PSF for the same project/type.
- `market_benchmark_psf` -- the URA median PSF used for benchmarking.
- `market_benchmark_txn_count` -- number of URA transactions in the
  benchmark window (must meet `scoring_config.min_txn_count` for validity).
- `is_deal` -- true when the blended score falls at or below the deal
  threshold.
- `alerted_at` -- when the user was notified about this deal (null = not
  yet alerted, used for alert dedup).
- `delisted_at` -- when the listing was detected as delisted.

**Relationships**:
- Each record **belongs to** exactly one `requirement` and one `listing`.
- Scoring is **parameterised by** the `scoring_config` (YAML).
- Market benchmarking draws on `transactions` (URA data) for
  `market_benchmark_psf` and `market_benchmark_txn_count`.

---

### 8. Tags

**Table**: `tags` | **Model**: `Tag`

Tags are user-applied labels on listings, enabling manual curation (e.g.,
"shortlist", "ignore", "favourite"). Each tag optionally carries a freeform
note.

**Relationships**:
- Each tag **belongs to** exactly one `user` and one `listing`.
- This forms a many-to-many bridge between `users` and `listings`.

---

### 9. Transactions (URA Data)

**Table**: `transactions` | **Model**: `Transaction`

Government transaction records from the Urban Redevelopment Authority (URA).
These are the ground truth for market pricing and serve as the market benchmark
in deal scoring.

**Key columns**:
- `project` -- development name (matched to listings and shortlist registry
  by project name).
- `property_type` -- condo, apartment, etc.
- `psf` -- transaction price per square foot.
- `contract_date` -- when the transaction occurred (used for rolling median
  windowing).
- `source` -- always `"URA"` for now.

**Data flow**:
- The PSF service queries transactions by `project` and `property_type`
  within a configurable rolling window (default 365 days for market
  benchmark, parameterised by `scoring_config.rolling_median_days`).
- The median PSF from matching transactions becomes
  `requirement_listings.market_benchmark_psf`.
- If fewer than `scoring_config.min_txn_count` transactions exist, the
  market benchmark is discarded and scoring falls back to listing-median
  only.

**Relationships**:
- No direct FK relationships to other tables. Connected logically via
  `project` + `property_type` matching to `listings` and
  `requirement_listings`.

---

### 10. Geocode Cache

**Table**: `geocode_cache` | **Model**: `GeocodeCache` | **Mixin**: `TimestampMixin`

Persistent cache for geocoded coordinates. The `GeocodingService` uses a
four-tier lookup cascade:

1. **Shortlist registry** (tier 1) -- coordinates from
   `config/shortlist.yaml` for known developments. Highest confidence (1.0).
2. **Geocode cache table** (tier 2) -- previously resolved results from
   API calls.
3. **OneMap API** (tier 3) -- Singapore government geocoding service.
   Confidence 0.9.
4. **Nominatim** (tier 4) -- OpenStreetMap fallback. Confidence 0.7.

Results from tiers 3 and 4 are persisted to the cache table for reuse.

**Key columns**:
- `lookup_key` -- normalised key built from `project | address` (unique
  index).
- `provider` -- which tier resolved the coordinates.
- `confidence` -- numeric confidence score (1.0 for registry, 0.9 for
  OneMap, 0.7 for Nominatim).

**Relationships**:
- No direct FK relationships. Connected logically to `listings` (enriches
  `lat`/`lon` fields) and `shortlist_registry` (tier 1 source).

---

### 11. LLM Usage

**Table**: `llm_usage` | **Model**: `LlmUsage`

Audit trail for LLM API calls across the system. Tracks token consumption,
model selection, and estimated cost.

**Key columns**:
- `model` -- which LLM model was used (e.g., `gpt-4o`, `claude-3.5-sonnet`).
- `user_id` (FK, nullable) -- which user triggered the call, if attributable.
- `environment` -- deployment environment (`development`, `staging`,
  `production`).
- `tokens_in`, `tokens_out` -- input and output token counts.
- `estimated_price_usd` -- estimated cost in USD.
- `operation` -- what triggered the call (e.g., `collector.llm_search`,
  `research.query`).

**Relationships**:
- Optionally **belongs to** a `user` (nullable FK).

---

### 12. Shortlist Registry (Non-DB)

**Source**: `config/shortlist.yaml` | **Loaded by**: `main.config.shortlist.load_registry()`

The shortlist registry is a YAML configuration file that defines the target
CBD developments the system monitors. It is the source of truth for:

- **Development matching** -- the `ShortlistMatchingService` matches listing
  `project` names against canonical names and aliases using exact
  (case-insensitive) and fuzzy matching.
- **Geocoding fallback** -- tier 1 of the `GeocodingService` uses registry
  coordinates before hitting external APIs.
- **Requirement targeting** -- the `target_areas` JSON column on
  `requirements` references canonical names from this registry.

**Structure per target area**:
- `canonical` -- official name used internally (e.g., "One Shenton").
- `aliases` -- alternative names found on property portals.
- `address` -- street address with Singapore postal code.
- `coordinates` -- `[lat, lon]` from OneMap.

**Current target areas**: One Shenton, V on Shenton, One Bernam,
Marina One Residences, Marina View Residences.

---

### 13. Scoring Config (Non-DB)

**Source**: `config/scoring.yaml` | **Loaded by**: settings/services

The scoring configuration controls how the analyst agent evaluates deals. It is
not stored in the database but parameterises the scoring logic that populates
`requirement_listings`.

**Parameters**:
- `deal_threshold_pct` (-10) -- PSF must be this percentage below the
  blended benchmark to qualify as a deal.
- `rolling_median_days` (90) -- window for computing rolling median PSF
  from active listings.
- `min_txn_count` (5) -- minimum URA transactions required for the market
  benchmark to be statistically valid.
- `benchmark_weights` -- listing median (0.4) and URA market (0.6) weights
  for the blended score.
- `psf_range` -- sanity bounds for rental PSF (2.0-8.0 $/sqft/month) and
  sale PSF (1200-3500 $/sqft).
- `grade_thresholds` -- qualitative grade cutoffs: strong_deal (-15%),
  deal (-10%), fair (0%), above (> 0%).

---

## Legacy Data Flow Summary (Historical Schema Context)

> **Note:** The diagram below documents the historical listing/alerting pipeline
> that originally introduced the legacy tables (`users`, `requirements`, `listings`,
> `listing_history`, `requirement_listings`, `tags`, `llm_usage`). Those runtime
> workflows (portal scraping, Telegram alerting, APScheduler jobs) are retired; see
> [`about/lay-and-land/data-flow.md`](../about/lay-and-land/data-flow.md) for the
> live static-map ingestion, export, home-product build, and GitHub Pages pipeline.

```
                  shortlist.yaml
                       |
                  [Registry]
                   /       \
    requirements  <         >  listings
         |        (matching)      |
         |                        |
    sources.yaml                  |
         |                        |
      sources -----> runs -----> listing_history
                                  |
                            (delta detection)
                                  |
                      requirement_listings  <--- transactions (URA)
                           |                     (market benchmark)
                      scoring.yaml
                      (deal scoring)
                           |
                     [alerts + reports]
                           |
                     [Telegram / PWA]
```

1. **Collection**: `sources` define portals. Each `run` fetches listings from
   a source. New listings are persisted to `listings`; every observation is
   recorded in `listing_history`.

2. **Matching**: The curator agent matches `listings` against `requirements`
   using the `shortlist_registry` for development name matching, plus budget,
   bedroom, and property type filters. Matches produce
   `requirement_listings` rows.

3. **Scoring**: The analyst agent computes PSF for each listing, then
   benchmarks it against (a) the rolling median PSF from peer listings and
   (b) the median PSF from URA `transactions`. The blended score, benchmark
   data, and deal flag are stored on `requirement_listings`.

4. **Alerting**: Deals where `is_deal = true` and `alerted_at IS NULL` are
   sent to users via Telegram. The `alerted_at` timestamp is set to prevent
   duplicate alerts.

5. **Enrichment**: The `GeocodingService` enriches listings with lat/lon
   coordinates using the four-tier cascade (registry, cache, OneMap,
   Nominatim), persisting results to `geocode_cache`.

6. **Audit**: LLM calls throughout the system (collector LLM search,
   research queries) are tracked in `llm_usage` for cost monitoring.

---

## Indexes

| Table | Index | Columns | Unique |
|-------|-------|---------|--------|
| `users` | `ix_users_telegram_user_id` | `telegram_user_id` | Yes |
| `requirements` | `ix_requirements_user_id_is_active` | `user_id`, `is_active` | No |
| `runs` | `ix_runs_source_id_started_at` | `source_id`, `started_at` | No |
| `listings` | `ix_listings_fingerprint` | `fingerprint` | Yes |
| `listings` | `ix_listings_project` | `project` | No |
| `listings` | `ix_listings_property_type` | `property_type` | No |
| `listing_history` | `ix_listing_history_listing_id_seen_at` | `listing_id`, `seen_at` | No |
| `requirement_listings` | `ix_requirement_listings_requirement_id_listing_id` | `requirement_id`, `listing_id` | No |
| `transactions` | `ix_transactions_project_property_type_contract_date` | `project`, `property_type`, `contract_date` | No |
| `geocode_cache` | `ix_geocode_cache_lookup_key` | `lookup_key` | Yes |
| `llm_usage` | `ix_llm_usage_created_at` | `created_at` | No |
| `llm_usage` | `ix_llm_usage_model` | `model` | No |
| `llm_usage` | `ix_llm_usage_user_id` | `user_id` | No |
| `llm_usage` | `ix_llm_usage_environment` | `environment` | No |

---

## Pydantic Schemas (Non-ORM)

In addition to the SQLAlchemy ORM models, the `collector_io` module defines
Pydantic schemas used within the collector agent pipeline:

- **`CollectorInput`** -- input to a collector run: source name, base URL,
  strategy, rate limit, and search filters (listing type, property type, area,
  developments).
- **`RawListing`** -- raw listing as extracted from a portal before
  normalisation. Contains the source-specific `raw_data` dict.
- **`NormalizedListing`** -- portal-agnostic listing conforming to the unified
  schema. Mirrors `Listing` columns but is a transient Pydantic model used
  during ingestion before persistence.
- **`CollectorOutput`** -- output from a collector run: list of normalised
  listings, counts, errors, and duration.

These schemas are transient (in-memory only) and bridge the gap between
portal-specific extraction and the database `Listing` model.

---

## Singapore Change Atlas persistence (Legacy Schema Parity)

> **Note:** Change Atlas product workflows were retired under Owner Decision A1; these
> PostgreSQL/PostGIS tables remain solely for Alembic migration history parity.

Change Atlas history tables live only in dedicated PostgreSQL/PostGIS migrations.

### Table and lineage graph

```text
change_atlas_source_releases
  ├──< change_atlas_fetch_observations
  ├──< change_atlas_event_version_sources >── change_atlas_event_versions
  │                                                 ├──< change_atlas_milestones
  │                                                 ├──< change_atlas_event_relationships
  │                                                 └──< change_atlas_geometry_versions
  └──< change_atlas_planning_parcel_versions

change_atlas_events ──< change_atlas_event_versions
change_atlas_events ──< change_atlas_event_relationships (target event)
```

`change_atlas_source_releases` content-addresses immutable bytes by source and
SHA-256 while retaining official release identity, evidence-retention mode,
schema revision/fingerprint, adapter version, byte/media/artifact metadata,
and supported source publication/effective dates. Repeated retrievals create
independent observations with durable keys, requested/final URLs, status,
response byte count, validators, adapter version, and failure diagnostics
rather than duplicate releases. Composite release/source keys prevent an
observation from attributing another source's bytes to itself. Successful
observations require a `2xx` response, unchanged observations require `304`,
and failures require diagnostics while allowing a missing response status.
Both release and observation rows are database-immutable after insert: update
and deletion are rejected even when no downstream foreign key would otherwise
prevent the mutation.

An event is stable identity; its versions retain revised facts. Source lineage
is many-to-many through `change_atlas_event_version_sources`, so a canonical
version may cite several releases and lineage is never only a JSON list. Every
link names the exact successful/not-modified fetch observation for the same
source and release. Deferred constraint triggers on both versions and links
allow same-transaction insertion order but reject commit when an accepted or
review-not-required version has no valid observation-backed source. Every
linked observation must have been fetched no later than both acceptance and
the start of the knowledge period. A whole-release citation is represented
explicitly as `{"scope": "whole_release"}`; empty evidence locators are never
valid. The persistence-ready `EventVersionSourceDTO` therefore requires the
resolved fetch time as the aware `evidence_observed_at` field; when parent
acceptance and knowledge context is supplied, DTO validation applies the same
chronology before database insertion.
Restrictive foreign keys prevent deletion of evidence or versions still used
by lineage. Milestone type, relationship type, commitment, and geometry role
remain validated non-empty source-facing strings until permanent taxonomies
are adopted. Milestones and relationships inherit the required lineage and
time boundaries of their non-null parent event version; they cannot become
independently accepted facts. Event versions also retain explicit owner code
and name, object-shaped limitations, and non-empty raw source status wording.
These canonical persistence rows accept pre-decision states plus `approved` and
`not_required`; rejected/superseded decisions and original-proposal preservation
belong to the dedicated immutable review lineage delivered by OpenSpec task 5.1.
Supersession is an immediate same-event composite foreign key, cannot point to
self, and must target a lower version number. Event-version identity and order
(`id`, `event_id`, `version_number`, and `supersedes_version_id`) are immutable
after insert: historical revisions create new rows rather than rewriting old
identity. Once accepted, every substantive fact, review decision, and source
attribution is immutable and the row cannot be de-accepted or deleted.
Milestone and relationship writes stage before parent acceptance; after the
parent is accepted, their insertion, update, reassignment, and deletion are
all rejected. Accepted-geometry rows also reject update and deletion. The only
updates are monotonic temporal transitions: an
open knowledge interval may close once; public activation may be added once
after acceptance and its open interval may close once. Bounds cannot move,
reopen, or be cleared; revised facts require a successor version.
Canonical writes stage a version as `proposed` or `needs_review` with no
acceptance or public-activation timestamp, insert every source link, milestone,
relationship, and geometry row, and then update the version to `approved` or
`not_required` in the same transaction.
The deferred canonical trigger validates the accepted graph at commit. Once a
parent is accepted, source-link insert, update, and deletion always fail, and
new geometry rows cannot be appended. Creating an initially accepted parent and
then adding its lineage is therefore invalid ordering. Geometry insertion locks
its parent before checking acceptance, so geometry-first ordering completes
before acceptance while acceptance-first ordering rejects the late insert. A
later deterministic release whose normalized event is unchanged leaves both the
accepted version and its sealed source links untouched; only a changed event
creates a staged successor with new release lineage. Before that successor is
accepted, the prior event knowledge interval and every open accepted geometry
knowledge interval belonging to the prior version close at the same successor
boundary. Non-spatial predecessors have no geometry rows and require no special
case. No-op parent updates and
permitted knowledge/public range closure do not reopen lineage mutation. The
source-link guard locks old and new parent rows in stable ID order before reading
acceptance state, so a concurrent acceptance either follows a completed source
mutation or makes the mutation fail. Milestone and relationship guards follow
the same parent-row locking order, so child-first writes finish before
acceptance while acceptance-first writes wait and then reject the stale child
mutation. Deferred lineage and spatial triggers use the same sorted
advisory-lock protocol for the event versions changed by a transaction.
Concurrent acceptance/source-link and geometry/parent writes therefore
serialize before validation; immutable superseded targets are not
advisory-locked, avoiding inverse row/advisory lock ordering.

### Time boundaries

Atlas queries keep four operational boundaries independent:

1. `observed_at` records when retrieval was attempted; it never implies that
   content changed or was accepted.
2. `knowledge_period` records when a canonical version was the accepted known
   state. Accepted/not-required versions for one event cannot overlap.
3. `effective_period` and optional `delivery_period` record source-world time;
   expected timing may instead be explicitly `unknown` or `unscheduled`.
4. `public_activation_period` records when a version was active in public
   publication and may lag acceptance.

`source_published_at`, `reviewed_at`, and `accepted_at` retain their separate
evidence and decision chronology. PostgreSQL `TSTZRANGE` is used for knowledge
and public activation; `DATERANGE` is used for effective and expected-delivery
time. Canonical ranges are non-empty, lower-inclusive, and upper-exclusive.
Bounded event and milestone delivery periods additionally require finite lower
and upper bounds. All DTO instants reject timezone-naive values. Accepted
knowledge cannot begin before `accepted_at`; public activation, when
present, cannot begin before either acceptance or the knowledge period.

### Geometry truth

Event versions declare exactly one geometry family: `point`, `line`,
`polygon`, or `non_spatial`. Spatial geometry versions use PostGIS
`geometry(Geometry, 4326)` and database checks require the declared family to
match Point/MultiPoint, LineString/MultiLineString, or Polygon/MultiPolygon.
Stored geometry must also be non-empty, two-dimensional, valid, and bounded to
WGS84 longitude/latitude coordinates. GeoJSON DTOs enforce the same finite 2D
bounds, require at least two LineString positions, and require polygon rings
to be closed with at least four positions and three distinct vertices.
Each row identifies its exact event-version source link and therefore its
source release, source ID, successful/not-modified fetch observation, evidence
locator, plan version, and source CRS EPSG code. Its role, adopted method,
precision, confidence, review state, effective range, and knowledge range
travel with the geometry. A `non_spatial` version cannot acquire a geometry
row through the family foreign key. Accepted geometry knowledge cannot begin
before the geometry's own acceptance or its parent event-version knowledge,
and the supporting observation cannot postdate the geometry knowledge start.
For approved geometry, that observation must exist by review; for
review-not-required geometry, it must exist by acceptance. Geometry DTOs carry
the resolved evidence observation timestamp so application validation can
enforce this chronology rather than treating an observation ID as evidence.
Deferred triggers also re-check these rules when a referenced observation,
parent version, or source link changes.
Canonical geometry rows for one event version and role cannot have overlapping
knowledge periods; unaccepted proposals may overlap while awaiting resolution.

Planning parcels are a separate high-volume versioned layer and accept only
Polygon/MultiPolygon rows. They independently retain the exact source release
and fetch observation plus source CRS, method, precision, confidence, and
structured evidence locator. Explicit GiST indexes support spatial plus
knowledge/effective geometry predicates and knowledge/effective/public parcel
range predicates; B-tree indexes support identity, review, and as-of
lookups, including reverse observation-to-lineage lookups. A parcel
observation cannot postdate the parcel knowledge start, and
optional public activation cannot begin before parcel knowledge. Application
DTOs expose discriminated GeoJSON values and do not leak
GeoAlchemy `WKBElement` objects beyond persistence.

### Assisted-extraction quarantine and review lineage

Allowlisted official HTML, PDF, and image evidence uses a separate durable
quarantine graph before it can contribute to canonical event versions:

```text
change_atlas_source_releases
  └──< change_atlas_normalized_documents
        └──< change_atlas_evidence_blocks
              └──< change_atlas_extraction_work
                    └──< change_atlas_extraction_attempts
                          └──< change_atlas_proposed_claims
                                ├──< change_atlas_proposed_claim_evidence
                                └──1 change_atlas_review_decisions
```

Normalization in `main.change_atlas.evidence_extraction` is admitted only for
an approved assisted source and an allowlisted media type. HTML is reduced to
stable semantic elements. PDF and image evidence must arrive with page,
cell, or bounding-box mappings from a pinned text/OCR boundary; opaque binary
content without reversible mappings fails closed. Structural identity is
stable across document revisions, while block content hashes drive selective
diffs and bounded neighboring context. Removed blocks become explicit
retraction inputs and never delete an accepted fact automatically.

The extraction work-key contract covers source and chunk identity, evidence and context
hashes, offsets, normalizer/chunker versions, prompt hash, resolved provider
model or deployment revision, response schema, taxonomy, resolver, decoding
parameters, and locale. The containing document revision remains lineage, not
an invalidator for an unchanged chunk. `PostgresExtractionRepository` admits only
approved assisted sources whose retained release hash, normalized revision,
contract source/version, and evidence lineage agree. It persists bounded context,
queues changed chunks idempotently, records unchanged work-key reuse by document
revision, and creates review-only retraction proposals for removed approved
evidence. The standalone extraction worker uses fenced PostgreSQL leases and
durable raw-response attempts for crash-safe replay.
Attempts retain model resolution, token usage, pricing provenance, errors, and
the optional single repair relationship. Unknown pricing never fabricates a
cost value.

Proposed values, validation outcomes, exact evidence spans, and original model
output are immutable. Evidence offsets and quote hashes must match the stored
normalized block before a claim can enter `needs_review`. Approval, edited
approval, or rejection is written through the durable review service only after
source-policy reviewer authorization and becomes a separate one-per-claim immutable
decision with reviewer identity and role. An approval record is still not a canonical event
write: a deterministic canonicalization transaction must consume it later.
Consequently provider, validation, retry, budget, or review failures cannot
replace an accepted event or the active public revision.
