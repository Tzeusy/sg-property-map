---
name: build-and-export-public-static-site
description: >
  End-to-end official data refresh, pinned basemap/font refresh, static dataset export,
  columnar home-product compilation, site assembly, verification, and GitHub Pages publish for
  the Singapore property map (`web/`). Run `scripts/refresh_and_publish.sh` from repo root.
  Use when refreshing data, rebuilding `build/map-site`, updating the public map, re-exporting
  datasets, re-ingesting URA/HDB/geodata, or publishing a new revision to Tzeusy/sg-property-map.
---

# Build & Export Public Static Site

End-to-end offline workflow: ingest official URA/HDB transactions and geodata, refresh changed
Protomaps vector basemap and font assets, export revisioned datasets from PostgreSQL, assemble
the MapLibre GL + PMTiles site (`web/` + `src/main/home_products/`) into `build/map-site/`,
verify hashes/budgets/parity with `uv run map-site-check`, and push to GitHub Pages
(`gh-pages` on `Tzeusy/sg-property-map`).

## Quick Start

```bash
# Dry run: phases 1-4 + map-site-check without pushing
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh --dry-run

# Full run: refresh, build, verify, and publish build/map-site to Tzeusy/sg-property-map (gh-pages)
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh
```

## Five Pipeline Phases (`scripts/refresh_and_publish.sh`)

### Phase 1 — Official Transaction Ingestion (URA + HDB)

Syncs URA private residential sale/rental transactions (`URA_API_ACCESS_KEY`) and HDB
resale/rental transactions (`data.gov.sg`) into PostgreSQL. Fails fast if `URA_API_ACCESS_KEY`
is unset unless `--allow-stale-ura` is explicitly passed. Skip with `--skip-transactions` or
`--skip-ingest`.

### Phase 2 — Pinned Map Assets & Geodata Baseline Ingestion

1. Refreshes Protomaps Singapore vector basemap PMTiles and pinned font glyphs into
   `build/map-assets/` (downloading only when the upstream build or pinned version changed):

   ```bash
   uv run map-assets-refresh --out build/map-assets
   ```

2. Runs baseline geodata ingestion (LTA DataMall bus stops/routes/services, committed LTA
   train-station shapefile, data.gov.sg amenities, Wikipedia reference lists, roads, and
   OpenStreetMap parks/supermarkets via `basemap_places`):

   ```bash
   uv run geo-baseline-load --dataset all
   ```

Skip with `--skip-assets` and/or `--skip-geodata`.

### Phase 3 — Staged Static Dataset Export

Exports all canonical PostgreSQL datasets into `build/static-public-map.staging` and atomically
swaps into `build/static-public-map/` on success (failed exports leave the previous export intact):

```bash
uv run public-map-export --output-dir build/static-public-map --dataset all
```

Skip with `--skip-export` to reuse an existing `build/static-public-map/` tree.

### Phase 4 — Static Map Site Assembly (`scripts/build_map_site.sh`)

Installs `web/` dependencies (`npm ci`, skipped with `--skip-npm-ci`), compiles database-free
columnar home products (`uv run --frozen home-products-build`), builds `web/dist/` with Vite,
enforces compressed transfer budgets (`node web/tools/budgets.mjs`), atomically promotes
`build/map-site/homes/manifest.json` while retaining the prior data revision, and assembles
`build/map-site/`:

```bash
scripts/build_map_site.sh \
  --source build/static-public-map \
  --assets build/map-assets \
  --base /sg-property-map/
```

### Phase 5 — Verification & Publish (`scripts/publish_static_public_to_repo.sh`)

- With `--dry-run`: runs `uv run map-site-check build/map-site --base /sg-property-map/` and stops before pushing.
- Without `--dry-run`: runs `scripts/publish_static_public_to_repo.sh --site build/map-site --target-repo https://github.com/Tzeusy/sg-property-map.git --target-branch gh-pages`, which verifies `build/map-site/` via `uv run --frozen map-site-check` (no database needed), copies `static-public/README.md`, root `LICENSE`, and `.nojekyll`, commits, and pushes to `gh-pages`.

To publish an already-built `build/map-site/` directly without a database:

```bash
scripts/publish_static_public_to_repo.sh \
  --site build/map-site \
  --target-repo https://github.com/Tzeusy/sg-property-map.git \
  --target-branch gh-pages
```

## Post-Release Verification & Rollback

```bash
# Run public journey subset against the live GitHub Pages site
npm --prefix web run journeys -- --url https://tze.how/sg-property-map/
```

To roll back a bad release, revert the latest commit on the `gh-pages` branch of
`Tzeusy/sg-property-map` and push `gh-pages`. To roll back a local static export revision, run
`uv run public-map-export --output-dir build/static-public-map --rollback`.

## Prerequisites

- PostgreSQL + PostGIS + pgvector running: `docker compose up -d postgres`
- `DATABASE_URL` environment variable set (for Phases 1–3)
- Operator API credentials loaded via `~/secrets/.{ENVIRONMENT}.env` or `.env` (`URA_API_ACCESS_KEY`, `LTA_DATAMALL_API_KEY`, `DATA_GOV_SG_API_KEY`, `ONEMAP_EMAIL`, `ONEMAP_PASSWORD`); never print or log secret values
- `uv sync` completed and Node.js 22+ available
- Git push access to `Tzeusy/sg-property-map` for Phase 5

## Troubleshooting

- **Missing `URA_API_ACCESS_KEY`**: Set it in `~/secrets/.{ENVIRONMENT}.env` or `.env`, or pass `--allow-stale-ura` if intentionally reusing existing URA records.
- **Basemap/font hash mismatch**: Re-run `uv run map-assets-refresh --out build/map-assets` to refresh `build/map-assets/assets.json`, then rebuild with `scripts/build_map_site.sh`.
- **Amenity shrinkage refusal**: `home-products-build` refuses amenity lists below half the prior published count; inspect upstream source health before overriding.
- **Size budget exceeded**: Check `web/tools/budgets.mjs` output against `web/budgets.json` caps (`shell <= 100 KiB`, `engine <= 450 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1.25 MiB`, single-home transactions `<= 64 KiB`).
