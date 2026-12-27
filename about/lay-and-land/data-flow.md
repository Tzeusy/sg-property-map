# Data Flow

This map traces Property Agent's three live data and verification paths under
[`RFC 0001`](../legends-and-lore/rfcs/0001-system-runtime-topology.md),
[`RFC 0002`](../legends-and-lore/rfcs/0002-data-collection-and-normalization.md), and
[`RFC 0003`](../legends-and-lore/rfcs/0003-static-public-publication-contract.md).

## 1. Official Transaction and Geodata Ingestion Flow

```mermaid
flowchart LR
    Refresh["scripts/refresh_and_publish.sh (Phases 1-2)"] --> Txn["URA & HDB collectors (src/main/collectors/)"]
    Refresh --> Assets["uv run map-assets-refresh -> build/map-assets/"]
    Assets --> Geo["uv run geo-baseline-load --dataset all (incl. basemap_places)"]
    Txn --> Normalize["Canonical property reconciliation & geocoding"]
    Geo --> Normalize
    Normalize --> DB["PostgreSQL + PostGIS + pgvector"]
```

- Phase 1 syncs official URA sale/rental transactions (`URA_API_ACCESS_KEY`) and HDB resale/rental datasets (`data.gov.sg`), reconciling canonical properties and persisting provenance.
- `uv run map-assets-refresh` fetches changed Protomaps Singapore vector basemap extracts and pinned fonts into `build/map-assets/` before Phase 2 so OpenStreetMap parks and supermarkets (`basemap_places`) come from the verified basemap extract.
- Phase 2 runs `uv run geo-baseline-load --dataset all` to refresh LTA DataMall bus stops/routes/services, LTA train station shapefiles, data.gov.sg amenities, Wikipedia reference lists, and road geometry under the source-safety guardrails in [`AGENTS.md`](../../AGENTS.md) and `openspec/specs/data-sources/spec.md`.

## 2. Static Export, Columnar Product Build, and GitHub Pages Publication Flow

```mermaid
flowchart LR
    DB["PostgreSQL analytical record"] --> Export["uv run public-map-export -> build/static-public-map/"]
    Export --> HomeBuild["uv run home-products-build (DB-free) + build/map-assets/"]
    HomeBuild --> SiteBuild["scripts/build_map_site.sh -> build/map-site/ + budgets.mjs"]
    SiteBuild --> SiteCheck["uv run map-site-check build/map-site"]
    SiteCheck --> Publish["scripts/publish_static_public_to_repo.sh --site build/map-site"]
    Publish --> Pages["Tzeusy/sg-property-map gh-pages (GitHub Pages)"]
    Pages --> Browser["Anonymous housing research (browser-local priorities, saved places & comparison)"]
```

- Phase 3 exports immutable, contract-validated datasets into `build/static-public-map/` via staging-and-swap promotion so failed exports never corrupt the previous export.
- Phase 4 runs `scripts/build_map_site.sh --source build/static-public-map --base <base>` to compile columnar home products (`home_index`, `home_signals`, `home_trends`, sharded `home_transactions`, `home_footprints`, and catalog datasets), build `web/dist/` with Vite, enforce `web/tools/budgets.mjs`, and atomically promote `build/map-site/homes/manifest.json`.
- Phase 5 runs `uv run map-site-check` (and, unless `--dry-run` is passed, delegates to [`scripts/publish_static_public_to_repo.sh`](../../scripts/publish_static_public_to_repo.sh) `--site build/map-site`) to validate hashes, base paths, and figure parity before pushing to the `gh-pages` branch of `Tzeusy/sg-property-map`.
- The published site serves purely static files from its own origin with zero third-party scripts or runtime API fallbacks.

## 3. Local Hermetic Gate and Landing Flow (`agentic-ci`)

```mermaid
flowchart LR
    Worktree["Committed developer/agent worktree"] --> Gate["just gate (tools/gate, offline bwrap sandbox)"]
    Gate --> Land["just land (tools/land) -> origin/main with governance trailers"]
    Land --> Watch["Independent cold tools/watch-main"]
```

- `just gate` verifies the committed git tree offline with synthetic-city data (`web/fixtures/city/`), Python/TS lint and type checks, unit/journey suites, dependency-direction scans, budgets, compatibility baseline checks, staging replay, and OpenSpec/project-shape checks.
- Landing a commit on `main` deploys nothing; GitHub Pages publication remains an explicit operator action.
