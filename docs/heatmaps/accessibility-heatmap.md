# Accessibility Signals & Personal Match

Accessibility signals let visitors prioritize Singapore homes by proximity to amenities,
schools, transit, expressways, regional affinity, and lease-normalized value — computed
offline in PostgreSQL, exported through `public_export`, compiled into columnar
`home_signals` by `home_products`, and weighted entirely in the browser inside `web/`.

## Pipeline Overview

```mermaid
flowchart LR
  PG["PostgreSQL\n(Properties, Amenities,\nRail, Expressways, Sales)"] --> Precompute["1. Precompute\nservices/heatmap_accessibility.py"]
  Precompute --> Export["2. Static Export\npublic_export -> accessibility_signals.json.gz"]
  Export --> Products["3. Columnar Compile\nhome_products -> home_signals"]
  Products --> Web["4. Client-Side Match\nweb/ (browser-local weights & MapLibre layers)"]
```

| Stage | Module / Command | Output |
| --- | --- | --- |
| **Precomputation** | `src/main/services/heatmap_accessibility.py` (invoked automatically during export) | `HeatmapAccessibilityScore` rows in PostgreSQL (`family_signals` JSON) |
| **Static Export** | `uv run public-map-export` (`src/main/public_export/`) | `accessibility_signals.json.gz` (contract `static-public/accessibility-signals` v1.0.0) |
| **Columnar Product** | `uv run home-products-build` (`src/main/home_products/`) | `home_signals` (per-home compact signal matrix aligned 1:1 with `home_index`) |
| **Client-Side Match** | `web/src/core/` + `web/src/ui/Priorities.tsx` + `web/src/map/` | Live personal-match colour measure, histogram, ranking, and score breakdown |

## 1. Offline Precomputation

During export, `src/main/services/heatmap_accessibility.py` computes normalized `[0.0, 1.0]`
signals per canonical property across facility families and virtual dimensions, storing each
property's signals in `HeatmapAccessibilityScore.family_signals`. Fingerprint-based
deduplication reuses the latest `HeatmapAccessibilityRun` when inputs are unchanged.

| Category | Dimensions | Signal Formula | Radius |
| --- | --- | --- | --- |
| Facility proximity (12) | `bus_stop`, `train_station`, `hawker_centre`, `hospital`, `park`, `police_station`, `preschool`, `school`, `childcare`, `shopping_mall`, `sports_facility`, `supermarket` | `max(0, 1 - distance / radius)` | 2,500 m |
| Regional affinity (5) | `northerner` (Woodlands), `northeaster` (Hougang), `malaysian` (Woodlands + Tuas), `westerner` (Choa Chu Kang), `eastie` (Tampines) | `max(0, 1 - distance / radius)` | 25,000 m |
| Centrality (1) | `centrality` (Shenton Way / CBD proximity) | `max(0, 1 - distance / radius)` | 12,000 m |
| Expressway (1) | `expressway` (perpendicular distance to nearest expressway polyline segment) | `max(0, 1 - distance / radius)` | 3,000 m |
| Value-for-money (1) | `value_for_money` (lease-normalized sale PSF percentile within floor-area bucket) | Percentile rank | N/A |

## 2. Static Export & Columnar Home Products

- `src/main/public_export/` joins the latest `HeatmapAccessibilityRun` scores with canonical
  `Property` records and emits `accessibility_signals.json.gz`, validated against
  `static_export_contract_snapshot.json`.
- `src/main/home_products/` compiles those exported signals offline (with zero database
  connection) into columnar `home_signals` aligned to canonical `home_index` IDs, omitting
  place signals and distances for homes whose location failed verification.

## 3. Client-Side Personal Match (`web/`)

Inside `web/`, visitors adjust weights across place signals, value, and optional browser-local
saved places in the Priorities drawer (`web/src/ui/Priorities.tsx`). Weighted match scores
update immediately from loaded data with zero network requests:

```text
score = sum(signal_i * weight_i) / sum(weight_i)
```

- Only active weights with available signals participate; missing signals remain explicit.
- Selecting a home while Personal Match is active shows each weighted priority's contribution
  in `HomePanel`.
- Priorities and saved places stay browser-local; shareable links carry weights without
  exposing private saved places unless explicitly opted in.

## Key Files

| File | Role |
| --- | --- |
| `src/main/services/heatmap_accessibility.py` | Offline signal precomputation (facility proximity, expressway, virtual dimensions) |
| `src/main/services/accessibility_weight_profiles.py` | Weight normalization and shared weighted-score helper |
| `src/main/public_export/service.py` & `contracts.py` | `accessibility_signals` dataset export and Pydantic schema contract |
| `src/main/home_products/` | DB-free compilation into columnar `home_signals` |
| `web/src/core/` & `web/src/ui/Priorities.tsx` | Browser-local priorities, match calculation, and URL carry-over |
| `openspec/specs/accessibility-heatmap-weight-profiles/spec.md` | Accessibility weight-profile specification |
| `openspec/specs/property-map-explorer/spec.md` | Public personal-match behavior (`REQ-property-map-explorer-009`) |
