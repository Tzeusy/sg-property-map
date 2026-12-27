# Accessibility Heatmap Weight Profiles

## Purpose

Defines the per-family accessibility signal precomputation pipeline, the normalized weighting contract, built-in and user-custom weight profiles, and the client-side scoring architecture. The system precomputes a signal matrix of `(property × dimension → score)` where each dimension can encode proximity, quality-weighted proximity, or any other pre-computable location attribute. The frontend loads this matrix once from a static dataset, applies user weights via dot product, and aggregates into grid cells entirely client-side — zero API calls after initial load.

## Requirements

### Requirement: Accessibility weight dimensions from facility families
The system SHALL derive accessibility radar dimensions from the set of operational `FacilityFamily` records in the database, plus a set of virtual dimensions not backed by facility families. Each facility-family dimension SHALL correspond to one facility family code. The dimension set MUST NOT be hardcoded in frontend or backend — it SHALL be resolved at runtime so that newly ingested facility families appear automatically. Virtual dimensions are defined in the dimensions endpoint.

ID: REQ-accessibility-heatmap-weight-profiles-001
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Accessibility weight dimensions from facility families
Scope: v1-mandatory

#### Scenario: Dimensions match active facility families
- **WHEN** the system resolves accessibility weight dimensions
- **THEN** it returns one dimension per `FacilityFamily` with `code` and `display_name`
- **AND** virtual dimensions are appended (centrality, expressway, regional affinity signals, value_for_money)
- **AND** the combined set is ordered alphabetically by code

#### Scenario: Overlapping dimensions excluded
- **WHEN** the accessibility dimensions endpoint is queried
- **THEN** dimensions that overlap with other dimensions (e.g., `train_station_exit` overlaps with `train_station`) are excluded from the response
- **AND** the excluded codes are defined in the endpoint, not hardcoded in the model

#### Scenario: Display names are concise
- **WHEN** facility family display names are shown on the radar chart
- **THEN** names are short enough to fit within the chart area without truncation (e.g., "MRT" not "Train station", "Sports" not "Sports facility", "Hawkers" not "Hawker centre", "Mall" not "Shopping mall", "Police" not "Police station", "Bus" not "Bus stop")

#### Scenario: New facility family appears after geodata ingestion
- **WHEN** a new `FacilityFamily` is ingested and the heatmap precomputation runs
- **THEN** the new family appears as a radar dimension in subsequent API responses
- **AND** weights that lack the new dimension treat it as zero-weighted

#### Scenario: Hidden-by-default flag
- **WHEN** a dimension has `hidden_by_default: true` in its schema
- **THEN** the frontend initializes it as hidden on first load (weight effectively 0)
- **AND** the user can unhide it via the eye toggle on the radar card

#### Scenario: Dimension tooltip
- **WHEN** a dimension has a non-null `tooltip` field in its schema
- **THEN** the radar card renders an info icon (ⓘ) next to the dimension label
- **AND** hovering or clicking the icon displays the tooltip text

### Requirement: Normalized weighting contract
The system SHALL define a weighting contract where each dimension weight is an integer in the range 0–100. At scoring time, the system SHALL normalize active weights (non-zero weights with matching signals) to sum-to-1. If a property has no matching signals for any active weight, it returns NaN and is excluded from grid-cell aggregation. Weights for unknown family codes (not in the current dimension set) SHALL be silently ignored.

ID: REQ-accessibility-heatmap-weight-profiles-002
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Normalized weighting contract
Scope: v1-mandatory

#### Scenario: Weights normalize to sum-to-1
- **WHEN** weights `{transport: 80, education: 40, healthcare: 0}` are applied
- **THEN** the system computes normalized weights as `{transport: 0.667, education: 0.333}`
- **AND** the healthcare signal is excluded from the weighted score (weight is 0)

#### Scenario: No matching signals returns NaN
- **WHEN** a property has no signals matching any active (non-zero) weight dimension
- **THEN** `applyWeights` returns NaN
- **AND** the property is excluded from grid-cell aggregation entirely

#### Scenario: Unknown family codes ignored
- **WHEN** weights include a family code not present in the current dimension set
- **THEN** the unknown code is silently dropped from the weight vector before normalization

### Requirement: Virtual accessibility dimensions
The system SHALL support signal dimensions beyond facility-family proximity. Virtual dimensions are defined in the accessibility dimensions endpoint and computed during precomputation. Each virtual dimension produces a signal value in [0.0, 1.0] per property.

ID: REQ-accessibility-heatmap-weight-profiles-003
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Virtual accessibility dimensions
Scope: v1-mandatory

#### Scenario: Centrality dimension
- **WHEN** the `centrality` dimension is active
- **THEN** the signal is computed as linear proximity decay from the CBD reference point (Shenton Way: 1.2762°N, 103.8508°E) with a 12km radius
- **AND** properties closer to the CBD score higher

#### Scenario: Regional affinity dimensions
- **WHEN** a regional dimension (`northerner`, `northeaster`, `malaysian`, `westerner`, `eastie`) is active
- **THEN** the signal is computed as linear proximity decay from the region's reference point with a 25km radius
- **AND** regional reference points are: northerner (Woodlands), northeaster (Hougang), malaysian (Woodlands + Tuas checkpoints, max of both), westerner (Choa Chu Kang), eastie (Tampines)
- **AND** regional dimensions are hidden by default

#### Scenario: Value-for-money dimension
- **WHEN** the `value_for_money` dimension is active
- **THEN** the signal is computed from lease-normalized sale PSF, percentile-ranked within sqft bucket
- **AND** PSF is normalized by dividing by remaining lease years (freehold and leases ≥500 years treated as 120 years)
- **AND** sqft buckets have boundaries at [500, 750, 1000, 1250, 1500, 2000]
- **AND** lower normalized PSF = higher score (better value)
- **AND** properties without sale transaction data with lease information have the signal omitted entirely (not set to a neutral value)

#### Scenario: Virtual dimension display names
- **WHEN** virtual dimensions are displayed on the radar card
- **THEN** they use thematic display names: centrality → "Raffles Renegades", northerner → "Yishun Yetis", malaysian → "Causeway Crew", westerner → "Jurong Junglers", eastie → "Tampines Tempests", value_for_money → "Value"

### Requirement: Per-family proximity signal precomputation
The heatmap accessibility precomputation pipeline SHALL compute and store individual proximity signals per facility family as a JSON dict (`family_signals` column, type `JSON`, mapping family_code → float) on each `HeatmapAccessibilityScore` row. This replaces storing a single blended `accessibility_score`. The final weighted score SHALL be computed on-the-fly at API response time using the requested weight vector. Using a JSON column (rather than one SQL column per family) ensures the schema adapts automatically when new facility families are ingested.

ID: REQ-accessibility-heatmap-weight-profiles-004
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Per-family proximity signal precomputation
Scope: v1-mandatory

#### Scenario: Precomputation stores per-family signals
- **WHEN** heatmap accessibility precomputation runs
- **THEN** each `HeatmapAccessibilityScore` row contains a `family_signals` JSON dict with one key per active facility family and one key per virtual dimension
- **AND** each signal value is a float in [0.0, 1.0] representing distance-decayed proximity or a quality/value score
- **AND** the default proximity radius is 2500m for facility families and 25km for regional dimensions
- **AND** virtual signals (centrality, expressway, regional, value_for_money) are computed and merged into `family_signals`

#### Scenario: Fingerprint changes when inputs change
- **WHEN** a new facility family is added, or virtual signal parameters change (radii, reference points, value-for-money parameters)
- **THEN** the precomputation input fingerprint changes (includes `virtual_signals` dict)
- **AND** the next precomputation run produces a full recomputation

#### Scenario: Omitted signals excluded from scoring
- **WHEN** a property lacks data for a virtual dimension (e.g., no sale transactions for value_for_money)
- **THEN** the signal key is omitted from `family_signals` entirely
- **AND** `applyWeights` treats the missing signal as non-participating (does not default to a neutral value)

### Requirement: Extensible signal matrix
The signal matrix SHALL support dimensions beyond pure proximity. Each signal value represents a pre-computable score in [0.0, 1.0] for a property against a dimension. Signal producers MAY combine proximity with quality weights (e.g., `proximity × location_quality_score`) to encode richer semantics. The client-side weighting contract is unchanged: `score = Σ(signal_i × user_weight_i) / Σ(user_weight_i)`.

ID: REQ-accessibility-heatmap-weight-profiles-005
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Extensible signal matrix
Scope: v1-mandatory

#### Scenario: Quality-weighted signal dimension
- **WHEN** a signal producer computes a dimension using `proximity × quality_score` from verified data
- **THEN** the resulting signal value is a float in [0.0, 1.0] stored in `family_signals`
- **AND** the frontend applies user weights identically to proximity-only signals — no frontend changes required

#### Scenario: New dimension appears automatically
- **WHEN** a new signal dimension is added to the precomputation pipeline
- **THEN** it appears in the exported `accessibility_signals` dataset `dimensions` array
- **AND** the frontend radar chart renders a new axis for it
- **AND** existing URL-shared weight vectors that lack the new dimension treat it as zero-weighted

### Requirement: Static accessibility signals dataset export
The static export pipeline SHALL produce an `accessibility_signals` dataset containing per-property proximity signal vectors. The dataset SHALL be gzip-compressed and registered with contract `static-public/accessibility-signals` v1.0.0.

ID: REQ-accessibility-heatmap-weight-profiles-006
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Static accessibility signals dataset export
Scope: v1-mandatory

#### Scenario: Dataset structure
- **WHEN** the static export runs
- **THEN** the `accessibility_signals` dataset contains an `items` array where each item has `project` (canonical name), `project_key` (normalized key), `lat`, `lon`, and `signals` (dict of dimension_code → float)
- **AND** a `dimensions` array listing all signal codes in sorted order
- **AND** a `total` count matching `items.length`

#### Scenario: Dataset uses latest precomputation run
- **WHEN** the static export builds the accessibility signals dataset
- **THEN** it reads from the most recent `HeatmapAccessibilityRun` and its associated `HeatmapAccessibilityScore` rows
- **AND** uses `family_signals` when available, falling back to legacy three-signal columns

#### Scenario: Empty dataset when no precomputation exists
- **WHEN** no `HeatmapAccessibilityRun` exists in the database
- **THEN** the dataset contains `items: [], total: 0, dimensions: []`

### Requirement: Client-side accessibility score computation
The frontend SHALL load the `accessibility_signals` static dataset once, cache it in memory, and compute weighted accessibility scores entirely client-side. No API calls SHALL be made for accessibility heatmap rendering after the initial dataset load.

ID: REQ-accessibility-heatmap-weight-profiles-007
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Client-side accessibility score computation
Scope: v1-mandatory

#### Scenario: Client-side weight application
- **WHEN** the user adjusts accessibility weights on the radar card
- **THEN** the frontend applies `applyWeights(signals, weights)` — a dot product with normalization identical to the backend `apply_weights` function
- **AND** the heatmap re-renders immediately without any network request

#### Scenario: Grid-cell aggregation
- **WHEN** the frontend has scored all properties
- **THEN** it aggregates scores into grid cells using the same bucketing algorithm as PSF heatmap aggregation
- **AND** picks the representative project per cell (highest count, then alphabetical)
- **AND** computes scale percentiles for color mapping

#### Scenario: Viewport filtering without point cap
- **WHEN** the map viewport changes
- **THEN** only grid cells within the viewport (plus padding) are included in the rendered result
- **AND** no point cap is applied for accessibility mode (client-side computation has no API cost)
- **AND** the sort-by-transaction-count cap used by PSF mode is NOT used for accessibility

#### Scenario: Kernel weight is uniform
- **WHEN** the accessibility heatmap mesh is built
- **THEN** each grid cell uses a kernel weight of 1 (not `transaction_count`)
- **AND** this ensures uniform hexagon size regardless of how many properties fall in a cell

#### Scenario: Dataset loaded once and cached
- **WHEN** the accessibility heatmap mode is activated
- **THEN** the frontend loads the signals dataset from the manifest
- **AND** caches the result in a module-level variable
- **AND** subsequent weight changes or viewport pans reuse the cached dataset without re-fetching

#### Scenario: Works identically in static-public and full mode
- **WHEN** the accessibility heatmap is activated in either static-public (GitHub Pages) or full mode (API-backed)
- **THEN** both code paths load the signals dataset from the export manifest and compute scores client-side
- **AND** neither path falls back to a live API call for accessibility scoring

### Requirement: Uniform accessibility heatmap opacity
The accessibility heatmap SHALL use uniform opacity for all rendered points. Color alone SHALL encode the average accessibility score per grid cell. Point size and opacity SHALL NOT vary based on the number of properties in a cell.

ID: REQ-accessibility-heatmap-weight-profiles-008
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Uniform accessibility heatmap opacity
Scope: v1-mandatory

#### Scenario: Uniform opacity regardless of property count
- **WHEN** the accessibility heatmap renders two cells — one containing 3 properties and one containing 1 property — with similar average scores
- **THEN** both cells are rendered with identical opacity and similar color
- **AND** neither cell is visually diminished due to lower property count

#### Scenario: Red-to-green color ramp
- **WHEN** the accessibility heatmap renders cells with varying average scores
- **THEN** cells use a red (worst) → yellow (mid) → green (best) color ramp
- **AND** the PSF/price blue→cyan→orange→red ramp is NOT used for accessibility
- **AND** colors are normalized using the 10th–90th percentile band (lowerPsf–upperPsf) with linear mapping (no power curve), so outlier zero-score cells don't compress the visible range
- **AND** the legend gradient matches the red→yellow→green ramp with tick values showing the percentile boundaries

### Requirement: Explicit weight initialization
When accessibility mode is activated, the frontend SHALL explicitly populate weights for all dimensions once the dimension list loads. Non-hidden dimensions default to 50; hidden-by-default dimensions default to 0. Weights SHALL NOT remain as an empty object — `applyWeights` treats missing keys as non-participating, so explicit values are required.

ID: REQ-accessibility-heatmap-weight-profiles-009
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Explicit weight initialization
Scope: v1-mandatory

#### Scenario: First load with no stored weights
- **WHEN** the user activates accessibility mode for the first time with no stored weights
- **THEN** a useEffect populates explicit weight values: 50 for non-hidden dimensions, 0 for hidden-by-default dimensions
- **AND** the radar polygon extends to 50% on visible axes

#### Scenario: Hidden-by-default dimensions start at zero
- **WHEN** a dimension has `hidden_by_default: true`
- **THEN** its weight is initialized to 0 and it appears in the hidden section of the radar card
- **AND** unhiding it does not change its weight — the user must drag or tap to set a non-zero value

### Requirement: Radar chart handle selection by proximity
The radar chart pointer-down handler SHALL select the nearest handle by Euclidean distance to the handle's rendered SVG position, not by perpendicular distance to the axis line. This prevents mis-selection when multiple handles overlap near the center (weight ≈ 0).

ID: REQ-accessibility-heatmap-weight-profiles-010
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Radar chart handle selection by proximity
Scope: v1-mandatory

#### Scenario: Clicking a zero-weight handle among non-zero handles
- **WHEN** one dimension is at weight 0 (handle at center) and adjacent dimensions are at weight 50
- **THEN** clicking near the center selects the zero-weight handle (nearest by distance to rendered position)
- **AND** does NOT drag an adjacent non-zero handle to 0

### Requirement: Accessibility precomputation trigger endpoint
The system SHALL expose `POST /api/pipeline/accessibility-precompute` for manually triggering the accessibility heatmap precomputation. The endpoint runs synchronously and returns the run_id, score count, and whether an existing run was reused.

ID: REQ-accessibility-heatmap-weight-profiles-011
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Accessibility precomputation trigger endpoint
Scope: v1-mandatory

#### Scenario: Trigger precomputation
- **WHEN** a POST request is made to `/api/pipeline/accessibility-precompute`
- **THEN** the system computes per-property proximity signals for all facility families
- **AND** returns `{status, message, run_id, score_count}`

#### Scenario: Unchanged inputs reuse existing run
- **WHEN** the precomputation input fingerprint matches an existing run
- **THEN** the endpoint returns `status: "reused"` without recomputing

#### Scenario: Ingestion panel button
- **WHEN** the user opens the Ingestion panel
- **THEN** a "Precompute Accessibility Heatmap" button is available alongside the periodic ingestion trigger

### Requirement: Full-mode manifest URL respects base path
The full-mode heatmap data provider SHALL derive the static export manifest URL from the frontend's configured base path (`import.meta.env.BASE_URL`), not from a hardcoded absolute path. This ensures the manifest is reachable when the application is served behind a path-prefixed reverse proxy (e.g., `/property-agent/api/static-export/manifest.json`).

ID: REQ-accessibility-heatmap-weight-profiles-012
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Full-mode manifest URL respects base path
Scope: v1-mandatory

#### Scenario: Path-prefixed deployment
- **WHEN** the frontend is served at a non-root base path (e.g., `/property-agent/`)
- **THEN** the manifest URL includes the base path prefix
- **AND** the client-side accessibility path activates successfully

### Requirement: Live API fallback for empty exported data
When the full-mode heatmap data provider receives an empty result from the exported dataset path (items.length === 0), it SHALL fall back to the live API endpoint rather than rendering an empty heatmap. This covers the case where the accessibility signals dataset has not been exported yet.

ID: REQ-accessibility-heatmap-weight-profiles-013
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Live API fallback for empty exported data
Scope: v1-mandatory

#### Scenario: No exported accessibility data available
- **WHEN** the accessibility signals dataset is not in the export manifest or returns empty
- **THEN** the provider calls `fetchTransactionHeatmap(params)` as a fallback
- **AND** the heatmap renders from live API data (slower but functional)

### Requirement: Heatmap hexagon fade-in animation
The accessibility heatmap SHALL animate hexagons on initial render and weight changes using a CSS fade-in transition.

ID: REQ-accessibility-heatmap-weight-profiles-014
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Heatmap hexagon fade-in animation
Scope: v1-mandatory

#### Scenario: Hexagons fade in on render
- **WHEN** the heatmap mesh renders or re-renders after a weight change
- **THEN** each hexagon applies a `heatmap-fade-in` CSS animation (0.35s ease)
- **AND** the transition is smooth enough to avoid visual jarring on weight adjustments

### Requirement: Transaction filters hidden in accessibility mode
When the accessibility heatmap mode is active, the map controls panel SHALL hide transaction-specific filters that are not applicable to accessibility scoring.

ID: REQ-accessibility-heatmap-weight-profiles-015
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Transaction filters hidden in accessibility mode
Scope: v1-mandatory

#### Scenario: Irrelevant filters hidden
- **WHEN** the heatmap mode is set to `accessibility`
- **THEN** the date range filter, room count filter, sqft filter, property class filter, and "Reset heatmap filters" button are hidden
- **AND** they reappear when switching back to PSF or Price mode

### Requirement: Default heatmap mode
The map shell SHALL initialize with accessibility as the default heatmap mode when no restored state is available.

ID: REQ-accessibility-heatmap-weight-profiles-016
Source: [Observed] f1b975a:openspec/specs/accessibility-heatmap-weight-profiles/spec.md#Default heatmap mode
Scope: v1-mandatory

#### Scenario: Fresh load defaults to accessibility
- **WHEN** the map shell mounts with no localStorage or URL state specifying a heatmap mode
- **THEN** the heatmap mode is set to `accessibility`
- **AND** the radar card is visible and the accessibility heatmap renders
