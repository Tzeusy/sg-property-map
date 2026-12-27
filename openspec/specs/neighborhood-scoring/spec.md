# Neighborhood Scoring

## Purpose

Defines how to compute a per-listing neighborhood quality score (0-100) for Singapore property locations, measuring proximity to amenities across seven categories. Scores are computed using a distance-decay model adapted from Walk Score for Singapore's context.

## Scoring Model

### Amenity Categories

| Category | Key Amenity Types | Max Category Points |
|---|---|---|
| Transport | MRT station (25), LRT station (15), Bus stop (10) | 50 |
| Food and Dining | Hawker centre (20), Supermarket (15), Restaurant cluster (10), Wet market (10) | 55 |
| Education | Primary school (20), Secondary school (15), Kindergarten (15), Childcare (10), International school (5) | 65 |
| Healthcare | Hospital (20), Polyclinic (15), CHAS clinic (10), Dental clinic (5) | 50 |
| Parks and Green Space | Park/nature reserve (20), Park connector (10), Fitness corner (5), Playground (5) | 40 |
| Community/Lifestyle | Community club (10), Library (10), Sports facility (10), Place of worship (5) | 35 |
| Daily Errands | Shopping mall (10), ATM/bank (5), Post office (5), AXS/SAM kiosk (5) | 25 |

### Distance Decay Function

Singapore-specific thresholds:
- 0-400m: Full score (within covered walkway radius)
- 400-800m: Gentle decay (1.0 -> 0.75)
- 800-1500m: Moderate decay (0.75 -> 0.25)
- 1500-2000m: Steep decay (0.25 -> 0.0)
- >2000m: Zero score

### Default Category Weights

| Category | Default | Families | Young Professionals | Retirees |
|---|---|---|---|---|
| Transport | 0.25 | 0.20 | 0.30 | 0.15 |
| Food | 0.20 | 0.15 | 0.25 | 0.25 |
| Education | 0.15 | 0.30 | 0.05 | 0.05 |
| Healthcare | 0.10 | 0.10 | 0.05 | 0.25 |
| Parks | 0.10 | 0.10 | 0.10 | 0.15 |
| Community | 0.10 | 0.10 | 0.15 | 0.10 |
| Errands | 0.10 | 0.05 | 0.10 | 0.05 |

### Score Bands

| Score | Label |
|---|---|
| 90-100 | Exceptional Neighborhood |
| 75-89 | Very Good Neighborhood |
| 60-74 | Good Neighborhood |
| 40-59 | Fair Neighborhood |
| 20-39 | Below Average |
| 0-19 | Poor |

## Data Sources

- **OneMap Themes API**: Primary source for amenity locations (100+ layers)
- **LTA DataMall**: MRT/bus stop locations and service frequency
- **data.gov.sg**: Hawker centres, schools, parks, clinics (GeoJSON/CSV)
- **MOE School Directory**: School locations and quality indicators
- **OneMap Routing API**: Walking distance enrichment (optional, for deal listings)

## Database Schema

### New Tables

- **amenity_cache**: category, amenity_type, name, lat, lon, source, source_id, extra_json, fetched_at, expires_at
- **neighborhood_scores**: listing_id, run_id, persona, composite_score, category sub-scores, score_band, distance_mode, computed_at
- **walking_distance_cache**: origin/dest coordinates, walking_meters, walking_seconds, provider, TTL

## Performance Strategy

- **Tier 1 (default)**: Haversine distance for all scoring (no API calls)
- **Tier 2 (enrichment)**: Walking distances via OneMap Routing for deal-grade listings only
- **Amenity refresh**: OneMap/LTA weekly, data.gov.sg monthly, MOE quarterly
- **Spatial indexing**: scipy KDTree for fast nearest-neighbor queries

## API Endpoints

- `GET /api/listings/{id}/neighborhood-score?persona=default` -- Single listing score
- `GET /api/listings/neighborhood-scores?persona=families&min_score=70` -- Bulk scores
- `GET /api/neighborhood/amenity-status` -- Data freshness status

## Pipeline Integration

Runs as a post-processing step after the Analyst Agent:
```
Collector -> Curator -> Analyst -> NeighborhoodScorer -> Reporter -> Notifier
```

## Configuration

Stored in `config/neighborhood_scoring.yaml` with configurable decay thresholds, nearest-K count, category weights, persona overrides, score bands, and refresh intervals.

## Requirements

### Requirement: Canonical amenity input contract
The system SHALL compute neighborhood scores from the canonical amenity catalog for core transport and food-retail facilities.

ID: REQ-neighborhood-scoring-007
Source: [Observed] f1b975a:openspec/specs/neighborhood-scoring/spec.md#Canonical amenity input contract
Scope: v1-mandatory

#### Scenario: Scoring job reads canonical amenities
- **WHEN** neighborhood scoring runs for a listing
- **THEN** amenity inputs are read from canonical amenity entities (not raw upstream payloads)
- **AND** each scoring input includes facility type, coordinates, and lifecycle status

#### Scenario: Scoring job honors as-of date
- **WHEN** neighborhood scoring is requested with an `as_of` date
- **THEN** only amenities active for that date are eligible as scoring inputs

### Requirement: Transport sub-score uses rail and bus coverage
The system SHALL include train stations and bus stops as separate transport contributors in the transport category score.

ID: REQ-neighborhood-scoring-008
Source: [Observed] f1b975a:openspec/specs/neighborhood-scoring/spec.md#Transport sub-score uses rail and bus coverage
Scope: v1-mandatory

#### Scenario: Transport score includes train access
- **WHEN** at least one train station is within scoring distance thresholds
- **THEN** the transport sub-score increases according to configured train-station weighting
- **AND** under-construction stations are excluded unless the scoring mode explicitly allows them

#### Scenario: Transport score includes bus access
- **WHEN** bus stops are within scoring distance thresholds
- **THEN** the transport sub-score increases according to configured bus-stop weighting

### Requirement: Food-retail access contributes to score
The system SHALL include hawker centres, supermarkets, and shopping malls as first-class contributors to food-retail scoring dimensions.

ID: REQ-neighborhood-scoring-009
Source: [Observed] f1b975a:openspec/specs/neighborhood-scoring/spec.md#Food-retail access contributes to score
Scope: v1-mandatory

#### Scenario: Hawker centre proximity affects score
- **WHEN** a hawker centre is within the configured food distance thresholds
- **THEN** the food and dining sub-score increases based on the hawker weighting and distance decay function

#### Scenario: Supermarket proximity affects score
- **WHEN** a supermarket is within the configured distance thresholds
- **THEN** the food-retail score increases based on supermarket weighting and distance decay

#### Scenario: Shopping mall proximity affects score
- **WHEN** a shopping mall is within the configured distance thresholds
- **THEN** the daily-errands or food-retail score component increases based on configured weighting and distance decay

### Requirement: Expressway proximity accessibility signal
The system SHALL compute an `expressway` accessibility signal measuring proximity to the nearest expressway segment. The signal SHALL use point-to-polyline-segment perpendicular distance and SHALL be stored in the `family_signals` JSON column alongside other accessibility signals.

ID: REQ-neighborhood-scoring-010
Source: [Observed] f1b975a:openspec/specs/neighborhood-scoring/spec.md#Expressway proximity accessibility signal
Scope: v1-mandatory

#### Scenario: Expressway signal computed during accessibility precompute
- **WHEN** the heatmap accessibility precompute pipeline runs
- **AND** expressway segments exist in the `road_line_segments` table (joined via `road_lines` where `road_class = 'expressway'`)
- **THEN** for each property anchor, the system SHALL compute the perpendicular distance to every expressway segment polyline
- **AND** take the minimum distance across all segments
- **AND** apply the proximity formula `max(0, 1 - distance_m / radius_m)` with a default radius of 3000m
- **AND** store the result as `family_signals["expressway"]` on the property's `HeatmapAccessibilityScore` row

#### Scenario: Point-to-segment distance uses perpendicular projection
- **WHEN** computing distance from a property point P to an expressway segment defined by vertices A→B
- **THEN** the system SHALL project P perpendicularly onto the line segment AB
- **AND** clamp the projection to the segment bounds (nearest endpoint if projection falls outside)
- **AND** compute haversine distance from P to the projected point

#### Scenario: Multi-vertex polyline segments decomposed into sub-segments
- **WHEN** an expressway segment polyline contains more than 2 vertices (e.g., [A, B, C, D])
- **THEN** the system SHALL decompose it into consecutive vertex pairs ([A→B], [B→C], [C→D])
- **AND** compute the minimum projection distance across all sub-segments

#### Scenario: No expressway data available
- **WHEN** the `road_line_segments` table contains no expressway segments
- **THEN** the `expressway` signal SHALL be set to 0.0 for all properties
- **AND** no error SHALL be raised

#### Scenario: Expressway signal participates in weighted scoring
- **WHEN** a user includes `expressway` in their accessibility weight profile
- **THEN** the signal value from `family_signals["expressway"]` SHALL be included in the weighted accessibility score calculation
- **AND** the signal SHALL be normalizable alongside all other accessibility dimensions

### Requirement: Expressway accessibility dimension registration
The system SHALL register `expressway` as a virtual accessibility dimension in the `/config/accessibility-dimensions` endpoint with display name "Expressways".

ID: REQ-neighborhood-scoring-011
Source: [Observed] f1b975a:openspec/specs/neighborhood-scoring/spec.md#Expressway accessibility dimension registration
Scope: v1-mandatory

#### Scenario: Dimension appears in accessibility dimensions list
- **WHEN** a client requests `GET /config/accessibility-dimensions`
- **THEN** the response SHALL include a dimension with `code: "expressway"` and `display_name: "Expressways"`
- **AND** `hidden_by_default` SHALL be `false`

#### Scenario: Dimension tooltip describes the heuristic
- **WHEN** the expressway dimension is returned by the dimensions endpoint
- **THEN** it SHALL include a `tooltip` explaining that the signal measures proximity to the nearest expressway segment as a heuristic for expressway access

#### Scenario: Radar card displays expressway axis
- **WHEN** the accessibility heatmap mode is active
- **THEN** the radar card SHALL display an "Expressways" axis
- **AND** the user SHALL be able to drag or set the weight for expressway proximity

### Requirement: Property and Place Context Boundary
Amenity and accessibility signals used by the public product SHALL be anchored to canonical properties or places and SHALL support browser-local priority match without requiring a live listing or server-owned persona.

ID: REQ-neighborhood-scoring-006
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public place context is evaluated
- **WHEN** an anonymous visitor focuses a property or place
- **THEN** available amenity and accessibility evidence is evaluated independently of live listing inventory

#### Scenario: Public priority weights are applied
- **WHEN** an anonymous visitor changes place-related weights
- **THEN** match context updates locally from published signals and exposes unavailable dimensions explicitly

### Requirement: Comparative static-network commute estimate
The system SHALL compute commute accessibility as a comparative estimate over a versioned static LTA/Atlas graph with explicit walk, in-vehicle proxy, transfer, and wait assumptions, and SHALL NOT present the result as a live ETA or timetable truth.

ID: REQ-neighborhood-scoring-012
Source: docs/decision-intelligence/metric-contracts.md#Comparative commute accessibility
Scope: v1-mandatory

#### Scenario: Current-network path is available
- **WHEN** a browser-local landmark and property connect through a complete current graph
- **THEN** the system reports the least-cost estimate, walk/in-vehicle/transfer/wait contributors, graph and formula revisions, route outline, confidence, and limitations
- **AND** comparisons are allowed only under identical graph and penalty revisions

#### Scenario: Frequency evidence is missing
- **WHEN** topology connects the endpoints but compatible service frequency is absent
- **THEN** the result is labeled `topology_only`
- **AND** the missing boarding contributor is explicit and no wait time is fabricated

#### Scenario: No path or graph is available
- **WHEN** endpoints are disconnected or required graph evidence is absent
- **THEN** the system returns respectively `disconnected` or `unavailable`
- **AND** does not silently bridge missing edges or call a live routing API
