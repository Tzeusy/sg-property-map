# 2026-03-17 Food-Retail Source Probe (pa-5i2.1)

This probe records pre-implementation source connectivity and payload-shape evidence
for `hawker_centre`, `shopping_mall`, and `supermarket`.

## Scope

- Probe date (UTC): `2026-03-17T03:21:34.969991+00:00`
- Probe runner: `scripts/probe_food_retail_sources.py`
- Output summary: `probe_summary.json`
- Candidate schema/sample extracts:
  - `shopping_mall_overpass_schema_sample.json`
  - `supermarket_data_gov_schema_sample.json`
  - `supermarket_overpass_schema_sample.json`

## Runbook (Reproducible)

Run from repository root:

```bash
uv run python scripts/probe_food_retail_sources.py
```

Optional custom output path:

```bash
uv run python scripts/probe_food_retail_sources.py \
  --output-dir docs/geodata/source-research/probes/2026-03-17-food-retail
```

Notes:

- The script uses bounded retries for transient statuses (`408`, `429`, `5xx`) with
  exponential backoff (`base=1s`, `2x`, cap `60s`, max `5` attempts).
- `DATA_GOV_SG_API_KEY` is consumed when present, but never printed or persisted.
- Probe artifacts include no secret values.

## Observed Dataset Shape / Counts

| Family | Candidate source | Observed rows | Shape highlights |
|---|---|---:|---|
| `hawker_centre` | `data_gov_sg_api` (`d_4a086da0a5553be1d89383cd90d07ecd`) | `129` | GeoJSON `features[]` with `Point` geometry; rich `properties` include `NAME`, `STATUS`, address metadata |
| `shopping_mall` | `osm_overpass` (`shop=mall`) | `274` | Overpass JSON `elements[]`; mixed OSM tags (`name`, `shop`, `operator`, address keys), heterogeneous optional fields |
| `supermarket` | `data_gov_sg_api` (`d_cac2c32f01960a3ad7202a99c27268a0`) | `526` | GeoJSON `features[]` with compact `properties` (`Name`, `Description`) and coordinates in geometry |
| `supermarket` | `osm_overpass` (`shop=supermarket`) | `600` | Overpass JSON `elements[]`; broad tag variance (`brand`, address keys, opening hours, website) |

## Decision Note (Primary/Fallback Strategy)

### `shopping_mall`

- Recommended primary: `onemap_themes_shopping_malls` (as scored in
  `docs/geodata/source-research/scorecards/2026-q1-sg-core-amenities.yaml`)
- Recommended fallback: `osm_overpass_shopping_malls`
- Emergency fallback: current `fixture_json` baseline during source outages

Rationale:

- Probe confirms OSM can provide broad mall coverage (`274`) and valid coordinates,
  but schema is noisy/heterogeneous and name consistency is weaker than a
  government thematic layer.
- Scorecard still favors OneMap as the canonical mall source for operational fit.

Operational risks:

- OneMap auth/token dependency must be validated in implementation (`pa-5i2.2`).
- OSM tagging drift and duplicate POIs require deterministic normalization rules.

### `supermarket`

- Recommended primary: `data_gov_sg_supermarkets` (`d_cac2c32f01960a3ad7202a99c27268a0`)
- Recommended fallback: `osm_overpass_supermarkets`
- Emergency fallback: current `fixture_json` baseline during transient failures

Rationale:

- Probe confirms data.gov source connectivity and stable GeoJSON shape (`526`) with
  low-field schema complexity (`Name`, `Description` + geometry).
- OSM probe confirms a viable fallback when data.gov is throttled/unavailable.

Operational risks:

- data.gov can return `429` without key; ingestion must keep strict per-host
  throttling and bounded backoff.
- OSM tag cardinality/quality varies by contributor and requires defensive mapping.

## OpenSpec Alignment (`sg-core-amenities-geodata/specs/data-sources/spec.md`)

- Initial source research baseline: this probe documents concrete source behavior,
  counts, and shape evidence for the food-retail families.
- data.gov mapped-layer feasibility: hawker and supermarket data.gov datasets are
  probed with explicit dataset IDs and observed payload structure.
- Authoritative source mapping: decision note selects explicit primary/fallback
  strategies for `shopping_mall` and `supermarket`.
- Rate-limit compliance guardrails: probe runner enforces bounded retries/backoff,
  and the decision note calls out `429` risk handling.
