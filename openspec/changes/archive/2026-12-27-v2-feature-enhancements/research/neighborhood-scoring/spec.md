# Neighborhood Scoring Specification

> **Non-normative obsolete design sketch.** This document predates the adopted
> housing-price doctrine and current geodata/accessibility implementation. Its
> source and scoring research may support a future dedicated change, but its
> listing storage, listing endpoints, Telegram alerts, persona persistence, and
> implementation plan are not approved; see the [package proposal](../../proposal.md).

## 1. Overview

This historical sketch explored how to compute a **neighborhood quality score** for
Singapore property locations. The score quantifies liveability by measuring
proximity to amenities that matter to residents -- transport, food, education,
healthcare, green space, and daily errands. Its listing-centered storage and
delivery assumptions are superseded; current work must build on canonical
properties, published geodata, and browser-local explicit priorities.

The design draws from Walk Score's distance-decay methodology, adapts it to
Singapore's planning context (400m walkable neighborhood radius, HDB town
planning standards), and layers in persona-based weighting so different user
types see scores tuned to their priorities.

---

## 2. Historical Goals (Listing-Centered Outputs Not Approved)

The goals below are the obsolete sketch's testable design targets, not current
requirements. Canonical-property/geodata research may be reconsidered separately;
listing pins, persisted personas, private endpoints, and Telegram delivery are not
approved by this document.

1. **Per-listing neighborhood score** (0-100) computed from proximity to
   categorized amenities, stored alongside listing data.
2. **Category sub-scores** so users can drill into what drives the overall
   number (e.g. "Transport: 92, Food: 78, Education: 45").
3. **Persona-based weighting** -- families, young professionals, and retirees
   each see a tailored composite score.
4. **PWA map integration** -- color-coded overlay and score badges on listing
   pins.
5. **Incremental computation** -- scores should be cacheable and recomputable
   on demand without re-fetching all amenity data.

---

## 3. Amenity Categories

The scoring model uses seven categories. Each category contains one or more
amenity types, sourced from specific datasets.

### 3.1 Transport

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| MRT station          |         25 | Highest impact on accessibility           |
| LRT station          |         15 | Lower frequency/coverage than MRT         |
| Bus stop (with data) |         10 | Points scale with service frequency       |

**Why it matters**: Singapore's urban planning guarantees covered walkways
within 400m of MRT stations. Proximity to rail is the single strongest
predictor of commute convenience and property value.

### 3.2 Food and Dining

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Hawker centre        |         20 | Quintessential Singapore amenity          |
| Supermarket          |         15 | Grocery access for daily needs            |
| Restaurant cluster   |         10 | Density of dining options                 |
| Wet market           |         10 | Fresh produce access                      |

**Why it matters**: Hawker centres are a defining feature of Singapore
neighborhoods. Proximity to affordable food and fresh groceries is consistently
ranked as a top priority by residents across all demographics.

### 3.3 Education

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Primary school       |         20 | MOE 1km priority admission zone           |
| Secondary school     |         15 | Less distance-sensitive for admissions    |
| Kindergarten         |         15 | Critical for families with young children |
| Childcare centre     |         10 | ECDA-registered centres                   |
| International school |          5 | Niche but relevant for expat personas     |

**Why it matters**: The MOE primary school 1km priority admission rule makes
school proximity a major driver of family housing decisions in Singapore.

### 3.4 Healthcare

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Hospital             |         20 | Emergency access                          |
| Polyclinic           |         15 | Subsidized primary care                   |
| CHAS clinic          |         10 | GP clinics under Community Health Assist   |
| Dental clinic        |          5 | Routine care                              |

**Why it matters**: Healthcare access is a baseline liveability factor,
especially critical for families with children and retirees.

### 3.5 Parks and Green Space

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Park / nature reserve|         20 | NParks-managed green space                |
| Park connector       |         10 | Linear green corridors for exercise       |
| Fitness corner       |          5 | Outdoor exercise equipment                |
| Playground           |          5 | Families with young children              |

**Why it matters**: Singapore's "City in a Garden" vision makes green space a
high-value amenity. Park connectors enable active commuting and recreation.

### 3.6 Community and Lifestyle

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Community club/centre|         10 | PA-managed activity hubs                  |
| Library              |         10 | NLB branches                              |
| Sports facility/gym  |         10 | ActiveSG and commercial gyms              |
| Place of worship     |          5 | Multi-faith consideration                 |

### 3.7 Daily Errands

| Amenity Type         | Max Points | Notes                                   |
|----------------------|-----------:|------------------------------------------|
| Shopping mall        |         10 | Consolidated retail and services          |
| ATM / bank           |          5 | Financial services                        |
| Post office          |          5 | SingPost outlets                          |
| AXS / SAM kiosk      |          5 | Bill payment and government services      |

---

## 4. Data Sources

### 4.1 OneMap Themes API

The primary data source. OneMap exposes 110+ thematic layers via the Themes
API. Relevant endpoints:

**Base URL**: `https://www.onemap.gov.sg/api/public/themesvc`

| Endpoint             | Purpose                                       |
|----------------------|-----------------------------------------------|
| `getAllThemesInfo`   | List all available themes with queryName       |
| `retrieveTheme`     | Get all POIs for a given theme queryName       |
| `checkThemeStatus`  | Check if a theme's data has been updated       |

**Known theme queryName values** (confirmed from documentation and R wrapper):

| Category    | queryName (confirmed/probable)                              |
|-------------|-------------------------------------------------------------|
| Transport   | `mrt_station`, `bus_stop`, `lrt_station`                    |
| Food        | `hawker_centres`, `supermarkets`                            |
| Education   | `kindergartens`, `childcare`, `schools`                     |
| Healthcare  | `chas_clinics`, `hospitals`, `polyclinics`                  |
| Parks       | `parks`, `park_connector_loop`                              |
| Community   | `community_clubs`, `libraries`                              |
| Errands     | `axs_stations`, `post_offices`                              |

**Note**: The exact queryName values must be verified at integration time by
calling `getAllThemesInfo`. The list above is based on documentation references
and may have changed. A discovery step should query all themes and map them to
our categories.

**Authentication**: Requires a registered API token from
`https://www.onemap.gov.sg/apidocs/register`. Token is passed via header.

**Response format**: Each theme returns an array of POIs with `NAME`,
`DESCRIPTION`, `LATITUDE`, `LONGITUDE`, and optional extra fields.

### 4.2 OneMap Routing API

**Base URL**: `https://www.onemap.gov.sg/api/public/routingsvc`

Used to compute actual walking distances/times (not just Euclidean distance)
between a listing and nearby amenities.

| Route Type | Use Case                                            |
|------------|-----------------------------------------------------|
| `walk`     | Walking distance to amenities (primary)             |
| `pt`       | Public transport routing (for transit score)         |
| `drive`    | Driving distance (secondary, for hospitals)          |
| `cycle`    | Cycling distance (park connectors)                   |

**Parameters**: `start` (lat,lon), `end` (lat,lon), `routeType`, `token`

**Rate limiting concern**: Computing walking routes for every listing-amenity
pair is expensive. See Section 7 for the caching and approximation strategy.

### 4.3 LTA DataMall

**Base URL**: `https://datamall.lta.gov.sg/ltaodataservice`

Provides transport-specific data not available through OneMap themes.

| Dataset            | Endpoint / Download                              | Use                        |
|--------------------|--------------------------------------------------|----------------------------|
| Bus Stops          | `/BusStops` (API)                                | All bus stop locations       |
| Bus Routes         | `/BusRoutes` (API)                               | Service frequency proxy      |
| Bus Services       | `/BusServices` (API)                             | Route coverage               |
| Train Stations     | Static GeoJSON download                          | MRT/LRT station locations    |
| Bus Arrival        | `/BusArrivalv2` (API)                            | Real-time frequency data     |

**Authentication**: Requires an Account Key (API key) passed via
`AccountKey` header. Register at `https://datamall.lta.gov.sg`.

**Transport frequency scoring**: The number of unique bus services at a bus
stop and the headway (frequency) of those services contribute to the transport
sub-score. A bus stop with 10 services is more valuable than one with 2.

### 4.4 data.gov.sg Datasets

Static and semi-static datasets published by Singapore government agencies.

| Dataset                              | Agency | Format        | Use                         |
|--------------------------------------|--------|---------------|-----------------------------|
| Hawker Centres                       | NEA    | GeoJSON       | Hawker centre locations      |
| General Information of Schools       | MOE    | CSV/API       | School directory with addresses |
| School Directory and Information     | MOE    | CSV/API       | School details, programmes   |
| CHAS Clinics                         | MOH    | GeoJSON       | GP clinic locations          |
| Health Facilities                    | MOH    | CSV/API       | Hospitals, polyclinics       |
| Parks                                | NParks | GeoJSON       | Park boundaries              |
| Park Facilities                      | NParks | GeoJSON       | Facilities within parks      |
| Park Connector Loop                  | NParks | GeoJSON       | Connector network            |
| Listing of Centre Services           | ECDA   | CSV/API       | Childcare/kindergarten       |
| Master Plan 2019 Subzone Boundary    | URA    | GeoJSON       | Planning area polygons       |

**API access**: `https://data.gov.sg/api/action/datastore_search` with
dataset resource IDs.

### 4.5 URA Planning Data

URA Master Plan 2019 provides planning area and subzone boundaries as GeoJSON
polygons. These are used to:
- Associate listings with planning areas/subzones
- Aggregate neighborhood scores at the subzone level for the map overlay
- Contextualize scores within Singapore's planning framework

Available at `https://data.gov.sg/collections/1749/view` (subzone boundaries)
and `https://data.gov.sg/collections/2104/view` (planning area boundaries).

---

## 5. Scoring Algorithm

### 5.1 How Walk Score Works (Reference)

Walk Score uses a distance-decay model across 13 amenity categories:

1. For each category, find the nearest N amenities.
2. Apply a **distance decay function**: full points at 0.25 miles (400m),
   linearly decaying to zero at 1.5 miles (2.4km).
3. Sum weighted category scores.
4. Adjust for **pedestrian friendliness** (intersection density, block length).
5. Normalize to 0-100.

**Score bands**: 90-100 Walker's Paradise, 70-89 Very Walkable, 50-69
Somewhat Walkable, 25-49 Car-Dependent, 0-24 Almost All Errands Require Car.

**Transit Score** uses a separate formula: service frequency x mode weight
(rail 2x, ferry 1.5x, bus 1x) x distance penalty.

### 5.2 Our Adapted Algorithm

We adapt Walk Score for Singapore's context, where nearly all CBD locations
are highly walkable. The differentiation comes from *what* is nearby, not
*whether* things are walkable.

#### Step 1: Amenity Discovery

For each listing location (lat, lon), find all amenities within a **2km
radius** using the Haversine formula for initial filtering, then optionally
refine with OneMap walking distance for the top candidates.

```
haversine_distance(lat1, lon1, lat2, lon2) -> meters
```

#### Step 2: Distance Decay Function

For each amenity, compute a proximity score using a piecewise linear decay:

```
def decay(distance_m: float) -> float:
    """Distance decay: 1.0 at 0m, linearly decaying to 0.0 at 2000m.

    Singapore-specific thresholds:
    - 0-400m:    Full score (within covered walkway radius)
    - 400-800m:  Gentle decay (comfortable walking distance)
    - 800-1500m: Moderate decay (walkable but less convenient)
    - 1500-2000m: Steep decay (edge of reasonable walking)
    - >2000m:    Zero score
    """
    if distance_m <= 400:
        return 1.0
    elif distance_m <= 800:
        return 1.0 - 0.25 * (distance_m - 400) / 400  # 1.0 -> 0.75
    elif distance_m <= 1500:
        return 0.75 - 0.50 * (distance_m - 800) / 700  # 0.75 -> 0.25
    elif distance_m <= 2000:
        return 0.25 - 0.25 * (distance_m - 1500) / 500  # 0.25 -> 0.0
    else:
        return 0.0
```

**Rationale for Singapore-specific thresholds**:
- 400m: Singapore government mandates covered walkways from MRT stations
  within this radius. This is the "no excuse not to walk" zone.
- 800m: Approximately a 10-minute walk. Most HDB towns are designed with
  amenities within this radius.
- 1500m: Upper limit of a comfortable walk in Singapore's tropical climate.
- 2000m: Hard cutoff. Beyond this, the amenity is not meaningfully "nearby".

#### Step 3: Category Score Computation

For each category, the score is computed from the **top K nearest amenities**
of each type within that category:

```
category_score = sum(
    amenity_type.max_points * decay(distance)
    for amenity_type in category.amenity_types
    for distance in nearest_k(listing, amenity_type, k=3)
) / category.max_possible_points * 100
```

The `nearest_k` function returns distances to the K nearest amenities of that
type. Using K=3 (rather than just K=1) rewards density: a location near three
hawker centres scores higher than one near a single hawker centre.

For each of the K nearest, apply a diminishing weight: the nearest gets weight
1.0, the second gets 0.5, the third gets 0.25.

```
k_weights = [1.0, 0.5, 0.25]
```

So the effective formula for a single amenity type within a category:

```
type_score = max_points * sum(
    k_weights[i] * decay(distances[i])
    for i, d in enumerate(sorted_distances[:K])
) / sum(k_weights[:min(K, len(sorted_distances))])
```

Each category sub-score is normalized to 0-100.

#### Step 4: Composite Score

The overall neighborhood score is a weighted sum of category sub-scores.
Default weights (persona-independent baseline):

| Category              | Weight |
|-----------------------|-------:|
| Transport             |   0.25 |
| Food and Dining       |   0.20 |
| Education             |   0.15 |
| Healthcare            |   0.10 |
| Parks and Green Space |   0.10 |
| Community/Lifestyle   |   0.10 |
| Daily Errands         |   0.10 |

```
composite_score = sum(weight * category_score for weight, category_score in zip(weights, scores))
```

The composite score is clamped to [0, 100] and rounded to the nearest integer.

#### Step 5: Persona Adjustment

Different user personas apply different category weights:

| Category              | Families | Young Professionals | Retirees |
|-----------------------|---------:|--------------------:|---------:|
| Transport             |     0.20 |                0.30 |     0.15 |
| Food and Dining       |     0.15 |                0.25 |     0.25 |
| Education             |     0.30 |                0.05 |     0.05 |
| Healthcare            |     0.10 |                0.05 |     0.25 |
| Parks and Green Space |     0.10 |                0.10 |     0.15 |
| Community/Lifestyle   |     0.10 |                0.15 |     0.10 |
| Daily Errands         |     0.05 |                0.10 |     0.05 |

**Families** heavily weight Education (school proximity for MOE 1km rule)
and Transport (school run, commute). **Young Professionals** prioritize
Transport (commute) and Food (dining options). **Retirees** prioritize
Healthcare and Food (hawker centres, wet markets).

Weights are stored in `config/neighborhood_scoring.yaml` and are
user-configurable. Users can also set custom weights via the API.

---

## 6. Score Bands

| Score | Label                    | Description                              |
|------:|--------------------------|------------------------------------------|
| 90-100| Exceptional Neighborhood | Top-tier access across all categories     |
| 75-89 | Very Good Neighborhood   | Strong access with minor gaps             |
| 60-74 | Good Neighborhood        | Adequate access, some categories weaker   |
| 40-59 | Fair Neighborhood        | Noticeable gaps in one or more categories |
| 20-39 | Below Average            | Limited access to key amenities           |
|  0-19 | Poor                     | Significant amenity gaps                  |

---

## 7. Performance and Caching Strategy

### 7.1 Problem

Computing neighborhood scores requires:
- Querying multiple theme APIs for amenity locations (one per theme)
- Computing distances between each listing and potentially hundreds of amenities
- Optionally computing walking routes via the routing API

For 5 shortlisted developments with ~50 active listings each, that is 250
listings x 7 categories x multiple amenity types = thousands of distance
calculations per scoring run.

### 7.2 Solution: Two-Tier Approach

**Tier 1: Haversine (default)**

Use Haversine (great-circle) distance for all scoring. This is a pure
computation with no API calls, making it fast and free. In Singapore's flat,
dense urban environment, Haversine distance correlates well with walking
distance for distances under 2km.

```python
from math import radians, sin, cos, sqrt, atan2

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000  # Earth radius in meters
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat/2)**2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon/2)**2
    return R * 2 * atan2(sqrt(a), sqrt(1-a))
```

**Tier 2: Walking Distance (optional enrichment)**

For listings flagged as "deal" or "strong deal" by the Analyst Agent, compute
actual walking distances to the top 3-5 nearest amenities per category using
the OneMap Routing API. This provides a more accurate score for the listings
users are most likely to act on.

Walking distances are cached in a `walking_distance_cache` table keyed by
`(origin_lat, origin_lon, dest_lat, dest_lon)` rounded to 4 decimal places
(~11m precision). Cache entries expire after 90 days (amenity locations rarely
change).

### 7.3 Amenity Data Caching

Amenity locations are relatively static. The refresh strategy:

| Data Source              | Refresh Interval | Storage                    |
|--------------------------|------------------|----------------------------|
| OneMap Themes            | Weekly           | `amenity_cache` table       |
| LTA Bus Stops/Routes     | Weekly           | `amenity_cache` table       |
| data.gov.sg datasets     | Monthly          | `amenity_cache` table       |
| MOE School Directory     | Quarterly        | `amenity_cache` table       |
| Walking distance cache   | 90-day TTL       | `walking_distance_cache`    |
| Computed scores          | Per scoring run  | `neighborhood_scores` table |

The `amenity_cache` table schema:

```
amenity_cache:
  id: int (PK)
  category: str           -- e.g. "transport", "food"
  amenity_type: str       -- e.g. "mrt_station", "hawker_centre"
  name: str
  lat: float
  lon: float
  source: str             -- e.g. "onemap", "lta_datamall", "data_gov_sg"
  source_id: str          -- Original ID from source
  extra_json: JSON        -- Source-specific metadata (bus service count, etc.)
  fetched_at: datetime
  expires_at: datetime
```

### 7.4 Spatial Indexing

For fast nearest-neighbor queries across potentially thousands of amenity
points, use an **R-tree** spatial index (via `rtree` Python package or
`scipy.spatial.KDTree`). The index is rebuilt when amenity data is refreshed.

```python
from scipy.spatial import KDTree
import numpy as np

# Build index from amenity coordinates
coords = np.array([[a.lat, a.lon] for a in amenities])
tree = KDTree(coords)

# Query: find all amenities within radius (in approximate degrees)
# 2km ~ 0.018 degrees latitude at Singapore's latitude
indices = tree.query_ball_point([listing.lat, listing.lon], r=0.018)
```

---

## 8. Historical Database Schema Sketch (Not Approved)

### 8.1 New Tables

```sql
CREATE TABLE amenity_cache (
    id INTEGER PRIMARY KEY,
    category VARCHAR(50) NOT NULL,
    amenity_type VARCHAR(100) NOT NULL,
    name VARCHAR(500),
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    source VARCHAR(50) NOT NULL,
    source_id VARCHAR(200),
    extra_json JSON,
    fetched_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP NOT NULL
);

CREATE INDEX idx_amenity_cache_type ON amenity_cache(amenity_type);
CREATE INDEX idx_amenity_cache_coords ON amenity_cache(lat, lon);

CREATE TABLE neighborhood_scores (
    id INTEGER PRIMARY KEY,
    listing_id INTEGER NOT NULL REFERENCES listings(id),
    run_id INTEGER REFERENCES runs(id),
    persona VARCHAR(50) NOT NULL DEFAULT 'default',
    composite_score SMALLINT NOT NULL,
    transport_score SMALLINT NOT NULL,
    food_score SMALLINT NOT NULL,
    education_score SMALLINT NOT NULL,
    healthcare_score SMALLINT NOT NULL,
    parks_score SMALLINT NOT NULL,
    community_score SMALLINT NOT NULL,
    errands_score SMALLINT NOT NULL,
    score_band VARCHAR(30) NOT NULL,
    computed_at TIMESTAMP NOT NULL,
    distance_mode VARCHAR(20) NOT NULL DEFAULT 'haversine',
    UNIQUE(listing_id, run_id, persona)
);

CREATE INDEX idx_neighborhood_scores_listing ON neighborhood_scores(listing_id);
CREATE INDEX idx_neighborhood_scores_band ON neighborhood_scores(score_band);

CREATE TABLE walking_distance_cache (
    id INTEGER PRIMARY KEY,
    origin_lat DOUBLE PRECISION NOT NULL,
    origin_lon DOUBLE PRECISION NOT NULL,
    dest_lat DOUBLE PRECISION NOT NULL,
    dest_lon DOUBLE PRECISION NOT NULL,
    walking_meters DOUBLE PRECISION NOT NULL,
    walking_seconds DOUBLE PRECISION NOT NULL,
    provider VARCHAR(20) NOT NULL DEFAULT 'onemap',
    computed_at TIMESTAMP NOT NULL,
    expires_at TIMESTAMP NOT NULL
);

CREATE UNIQUE INDEX idx_walking_cache_pair
    ON walking_distance_cache(origin_lat, origin_lon, dest_lat, dest_lon);
```

### 8.2 Listing Model Extension

Add to the `listings` table response (via join or denormalization):

```python
class ListingWithScore(BaseModel):
    # ... existing listing fields ...
    neighborhood_score: int | None = None
    neighborhood_band: str | None = None
    neighborhood_sub_scores: dict[str, int] | None = None
```

---

## 9. Historical Configuration Sketch (Not Approved)

### 9.1 config/neighborhood_scoring.yaml

```yaml
# Neighborhood Scoring Configuration

# Distance decay thresholds (meters)
decay:
  full_score_radius: 400     # Full points within this distance
  gentle_decay_end: 800      # Gentle decay zone ends here
  moderate_decay_end: 1500   # Moderate decay zone ends here
  cutoff: 2000               # No points beyond this distance

# Number of nearest amenities to consider per type
nearest_k: 3
k_weights: [1.0, 0.5, 0.25]

# Default category weights (must sum to 1.0)
default_weights:
  transport: 0.25
  food: 0.20
  education: 0.15
  healthcare: 0.10
  parks: 0.10
  community: 0.10
  errands: 0.10

# Persona weight overrides
personas:
  families:
    transport: 0.20
    food: 0.15
    education: 0.30
    healthcare: 0.10
    parks: 0.10
    community: 0.10
    errands: 0.05
  young_professionals:
    transport: 0.30
    food: 0.25
    education: 0.05
    healthcare: 0.05
    parks: 0.10
    community: 0.15
    errands: 0.10
  retirees:
    transport: 0.15
    food: 0.25
    education: 0.05
    healthcare: 0.25
    parks: 0.15
    community: 0.10
    errands: 0.05

# Score bands
bands:
  - { min: 90, label: "Exceptional Neighborhood" }
  - { min: 75, label: "Very Good Neighborhood" }
  - { min: 60, label: "Good Neighborhood" }
  - { min: 40, label: "Fair Neighborhood" }
  - { min: 20, label: "Below Average" }
  - { min: 0,  label: "Poor" }

# Amenity data refresh intervals
refresh:
  onemap_themes_days: 7
  lta_datamall_days: 7
  data_gov_sg_days: 30
  moe_schools_days: 90
  walking_cache_ttl_days: 90

# Walking distance enrichment
walking_enrichment:
  enabled: true
  # Only compute walking distances for listings with these deal grades
  deal_grades: ["strong_deal", "deal"]
  # Max walking distance API calls per scoring run (rate limit protection)
  max_api_calls_per_run: 100
```

---

## 10. Historical Service Architecture (Not Approved)

### 10.1 New Service: NeighborhoodScoringService

```
src/main/services/neighborhood_scoring.py
```

Responsibilities:
- Load and cache amenity data from all sources
- Compute category sub-scores for a listing location
- Apply persona weights and produce composite score
- Store scores in `neighborhood_scores` table
- Optionally enrich with walking distances

Public interface:

```python
class NeighborhoodScoringService:
    async def refresh_amenity_data(self, session: AsyncSession) -> RefreshResult
    async def score_listing(
        self, session: AsyncSession, listing: Listing, persona: str = "default"
    ) -> NeighborhoodScore
    async def score_listings_batch(
        self, session: AsyncSession, listings: list[Listing], persona: str = "default"
    ) -> list[NeighborhoodScore]
    async def get_score(
        self, session: AsyncSession, listing_id: int, persona: str = "default"
    ) -> NeighborhoodScore | None
    async def enrich_with_walking_distances(
        self, session: AsyncSession, listing: Listing, score: NeighborhoodScore
    ) -> NeighborhoodScore
```

### 10.2 New Service: AmenityDataService

```
src/main/services/amenity_data.py
```

Responsibilities:
- Fetch amenity data from OneMap Themes API
- Fetch transport data from LTA DataMall
- Fetch static datasets from data.gov.sg
- Normalize all amenity data into the `amenity_cache` table
- Build and maintain spatial index

### 10.3 Integration with Existing Services

The `NeighborhoodScoringService` integrates with:

- **GeocodingService** (existing): Resolve listing lat/lon before scoring.
  Listings without coordinates cannot be scored.
- **Analyst Agent** (existing): After PSF scoring, trigger neighborhood
  scoring. The deal grade from the Analyst determines whether walking distance
  enrichment is applied.
- **Reporter Agent** (existing): Include neighborhood scores in daily
  summaries and listing tables.

### 10.4 Pipeline Integration

Neighborhood scoring runs as a post-processing step after the Analyst Agent:

```
Collector -> Curator -> Analyst -> NeighborhoodScorer -> Reporter -> Notifier
```

The scoring step is implemented as a new node in the LangGraph pipeline graph,
positioned after the Analyst node and before the Reporter node.

---

## 11. Historical API Endpoints (Not Approved)

### 11.1 Listing Scores

```
GET /api/listings/{listing_id}/neighborhood-score?persona=default
```

Response:
```json
{
  "listing_id": 42,
  "persona": "default",
  "composite_score": 82,
  "score_band": "Very Good Neighborhood",
  "sub_scores": {
    "transport": 95,
    "food": 78,
    "education": 65,
    "healthcare": 72,
    "parks": 88,
    "community": 80,
    "errands": 75
  },
  "nearest_amenities": {
    "transport": [
      {"name": "Tanjong Pagar MRT", "type": "mrt_station", "distance_m": 320}
    ],
    "food": [
      {"name": "Amoy Street Food Centre", "type": "hawker_centre", "distance_m": 450}
    ]
  },
  "distance_mode": "haversine",
  "computed_at": "2026-02-07T10:30:00Z"
}
```

### 11.2 Bulk Scores

```
GET /api/listings/neighborhood-scores?persona=families&min_score=70
```

Returns scores for all active listings, filterable by persona and minimum
score. Used by the PWA map to render the overlay.

### 11.3 Amenity Data Status

```
GET /api/neighborhood/amenity-status
```

Returns the freshness status of each amenity data source (last fetched,
record count, next refresh).

---

## 12. Historical PWA Integration (Not Approved)

### 12.1 Map Overlay

The React PWA (using Leaflet) adds a neighborhood score layer:

- **Color-coded circles** around each listing pin, where color maps to score
  band (green = exceptional, yellow = good, orange = fair, red = poor).
- **Score badge** on pin tooltip showing composite score and band.
- **Category breakdown popover** when clicking a listing pin.
- **Persona selector** dropdown to switch between Default, Families, Young
  Professionals, and Retirees views.

### 12.2 Filter Controls

Add a "Minimum Neighborhood Score" slider filter (0-100) that hides
listings below the threshold. This complements the existing PSF-based
deal filters.

---

## 13. Historical Telegram Integration (Not Approved)

### 13.1 Score in Alerts

When a deal alert is sent via Telegram, append neighborhood score:

```
[DEAL] One Bernam 2BR 700sqft $3,800/mo (PSF $5.43, -12%)
Neighborhood: 82/100 (Very Good)
  Transport 95 | Food 78 | Education 65
```

### 13.2 Score Command

```
/neighborhood <listing_id> [persona]
```

Returns the full neighborhood score breakdown for a listing, including
nearest amenities with distances.

---

## 14. External Dependencies

| Dependency              | Purpose                           | License    |
|-------------------------|-----------------------------------|------------|
| `scipy`                 | KDTree for spatial indexing        | BSD        |
| `httpx` (existing)      | Async HTTP for API calls          | BSD        |
| `geojson`               | Parse GeoJSON from data.gov.sg    | BSD        |

Note: `rtree` (libspatialindex wrapper) is an alternative to scipy KDTree
but adds a C library dependency. For our scale (< 100k amenity points),
scipy KDTree is sufficient and already available as a transitive dependency.

Optional future dependency:
- `pandana` -- Network analysis library that can compute accessibility scores
  using actual street network distances from OpenStreetMap. Would replace the
  Haversine + OneMap routing approach with a more sophisticated graph-based
  calculation. Requires downloading OSM data for Singapore.

---

## 15. Risks and Mitigations

| Risk                                          | Impact | Mitigation                                   |
|-----------------------------------------------|--------|----------------------------------------------|
| OneMap Themes API changes query names          | Medium | Discovery step queries `getAllThemesInfo` on each refresh; alert if expected themes are missing |
| OneMap API rate limits                         | Medium | Aggressive caching; weekly refresh; batch requests |
| LTA DataMall API key quota                     | Low    | Cache bus stop data weekly; minimal API calls |
| Amenity data staleness                         | Low    | Configurable TTLs; `checkThemeStatus` for delta updates |
| Score accuracy vs. actual walking experience   | Medium | Haversine is good enough for ranking; walking distance enrichment for top deals |
| Tropical climate makes distance thresholds different from Walk Score | Low | Singapore-specific decay function with 400m/800m/1500m/2000m thresholds based on local planning standards |
| CBD bias: all CBD locations may score similarly | Medium | Include density weighting (more amenities = higher score even if all are "close") |

---

## 16. Historical Implementation Sketch (Not Approved)

The phases below are preserved for research traceability. They are not tasks or
authorization and include listing-first/private delivery assumptions that a
future change must discard.

### Phase 1: Foundation (MVP)

1. Create `amenity_cache` and `neighborhood_scores` tables (Alembic migration)
2. Implement `AmenityDataService` with OneMap Themes fetching
3. Implement `NeighborhoodScoringService` with Haversine-only scoring
4. Add `config/neighborhood_scoring.yaml`
5. Integrate into pipeline after Analyst Agent
6. Add `/api/listings/{id}/neighborhood-score` endpoint
7. Tests for scoring algorithm, decay function, persona weighting

### Phase 2: Enrichment

1. Add LTA DataMall integration for transport frequency data
2. Add data.gov.sg dataset integration (hawker centres, schools, parks)
3. Implement walking distance enrichment via OneMap Routing API
4. Add walking distance cache table and management
5. Add spatial indexing for faster nearest-neighbor queries

### Phase 3: Frontend

1. Add neighborhood score layer to PWA Leaflet map
2. Add persona selector and score filter controls
3. Add score breakdown popover on listing pins
4. Add Telegram `/neighborhood` command
5. Include scores in deal alert messages

### Phase 4: Refinement

1. Tune weights and thresholds based on user feedback
2. Add custom weight API for user-defined persona weights
3. Explore pandana integration for network-based distances
4. Add score comparison between listings
5. Historical score tracking (did the neighborhood improve?)

---

## 17. Open Questions

1. **Should we use Euclidean distance or Haversine?** Haversine is more
   correct but the difference at Singapore's scale (< 2km) is negligible.
   Decision: use Haversine for correctness at minimal cost.

2. **How to handle amenities that close or move?** The `checkThemeStatus`
   endpoint can detect changes. When amenity data is refreshed, scores for
   affected listings should be recomputed.

3. **Should scores be stored per-run or as a latest snapshot?** Per-run
   enables historical tracking but increases storage. Decision: store per-run
   with a `latest` view for fast lookups.

4. **How to handle listings without coordinates?** They cannot be scored.
   The GeocodingService should be run first. Listings that fail geocoding
   get a null neighborhood score.

5. **Should the transport sub-score incorporate actual service frequency?**
   Yes, in Phase 2. A bus stop with 20 services is more valuable than one
   with 2 services. LTA DataMall provides this data.

6. **What is the right K for nearest-K amenities?** K=3 is the initial
   default. This can be tuned per amenity type (e.g., K=1 for MRT stations
   since you typically use the nearest one, K=5 for restaurants since
   variety matters).

---

## 18. References

- [Walk Score Methodology](https://www.walkscore.com/methodology.shtml)
- [Walk Score - How It Works](https://www.walkscore.com/how-it-works/)
- [Transit Score Methodology](https://www.walkscore.com/transit-score-methodology.shtml)
- [OneMap API Documentation](https://www.onemap.gov.sg/apidocs/)
- [OneMap Themes API](https://www.onemap.gov.sg/apidocs/themes)
- [OneMap Routing API](https://www.onemap.gov.sg/apidocs/routing)
- [LTA DataMall](https://datamall.lta.gov.sg/content/datamall/en.html)
- [LTA DataMall API User Guide v6.7](https://datamall.lta.gov.sg/content/dam/datamall/datasets/LTA_DataMall_API_User_Guide.pdf)
- [data.gov.sg - Hawker Centres (GeoJSON)](https://data.gov.sg/datasets/d_4a086da0a5553be1d89383cd90d07ecd/view)
- [data.gov.sg - MOE School Directory](https://data.gov.sg/collections/457/view)
- [data.gov.sg - CHAS Clinics](https://data.gov.sg/datasets/d_548c33ea2d99e29ec63a7cc9edcccedc/view)
- [data.gov.sg - NParks Parks](https://data.gov.sg/collections/1489/view)
- [data.gov.sg - Park Connector Loop](https://data.gov.sg/datasets/d_a69ef89737379f231d2ae93fd1c5707f/view)
- [data.gov.sg - URA Master Plan 2019 Subzone Boundary](https://data.gov.sg/collections/1749/view)
- [Pandana - Network Analysis Library](https://github.com/UDST/pandana)
- [onemapsgapi R Package](https://cran.r-project.org/web/packages/onemapsgapi/onemapsgapi.pdf)
- [Singapore Land Authority - OneMap](https://www.sla.gov.sg/geospatial/onemap/)
- [ETH Zurich - Measuring Walkability in Singapore](https://www.ivt.ethz.ch/en/vpl/projects/walkability-singapore.html)
