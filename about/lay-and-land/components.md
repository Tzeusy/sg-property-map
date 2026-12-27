# Component Map

This map inventories the live codebase components implementing the adopted doctrine
([`vision.md`](../heart-and-soul/vision.md)), accepted RFCs
([`RFC 0001`](../legends-and-lore/rfcs/0001-system-runtime-topology.md),
[`RFC 0003`](../legends-and-lore/rfcs/0003-static-public-publication-contract.md),
[`RFC 0005`](../legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md)), and
active OpenSpec contracts.

## High-Level Topology

```mermaid
flowchart TD
    Sources["Official & open sources (URA, HDB, OneMap, LTA, data.gov.sg, OSM/Protomaps)"] --> Collect["src/main/collectors/ & geodata/"]
    Collect --> DB["PostgreSQL + PostGIS + pgvector (docker/postgres)"]
    DB --> Services["src/main/services/, heatmap/, & application/"]
    Services --> Export["src/main/public_export/ (revisioned store)"]
    Export --> HomeProducts["src/main/home_products/ (DB-free columnar + assets)"]
    HomeProducts --> Web["web/ (MapLibre GL + PMTiles static app)"]
    Web --> Pages["Tzeusy/sg-property-map gh-pages (GitHub Pages)"]
    Gate["tools/ + justfile (agentic-ci)"] -. verifies .-> Export
    Gate -. verifies .-> HomeProducts
    Gate -. verifies .-> Web
```

## Component Inventory

| Area | Primary path | Responsibility | Depends on |
| --- | --- | --- | --- |
| Property map (`web/`) | [`web/`](../../web/) | Anonymous MapLibre GL + PMTiles research app (`src/core/`, `src/map/`, `src/ui/`, `src/agent/`), synthetic-city fixtures, browser journeys, budgets, and map tooling (`web/tools/`) | Columnar home products, pinned basemap/font assets |
| Home products & map assets | [`src/main/home_products/`](../../src/main/home_products/) | Database-free compiler turning verified exports and building footprints into columnar home products plus hash-pinned Protomaps/OSM basemap & font refresh (`home-products-build`, `map-assets-refresh`, `map-site-check`) | Exported JSON/GeoJSON datasets, `pmtiles`, `shapely`, `mapbox-vector-tile` |
| Public export | [`src/main/public_export/`](../../src/main/public_export/) | Revisioned static dataset export, Pydantic contract snapshot governance (`static_export_contract_snapshot.json`), and parity verification (`public-map-export`, `public-map-verify`) | `application/`, `services/`, `heatmap/`, DB, revision store |
| Application queries | [`src/main/application/`](../../src/main/application/) | Framework-neutral typed read operations over PostgreSQL consumed by `public_export` | `services/`, `models/`, caller-owned `AsyncSession` |
| Domain services & heatmap semantics | [`src/main/services/`](../../src/main/services/), [`src/main/heatmap/`](../../src/main/heatmap/) | Canonical property resolution, geocoding, accessibility precomputation, PSF/price aggregation, and shared heatmap filter semantics (`filter_semantics.shared.json`) | `models/`, `db/`, `config/` |
| Collectors & geodata | [`src/main/collectors/`](../../src/main/collectors/), [`src/main/geodata/`](../../src/main/geodata/) | Source-safe URA and HDB transaction collectors plus LTA, data.gov.sg, Wikipedia, and `basemap_places` geodata ingestion (`geo-baseline-load`) | External official/open sources, `config/`, PostgreSQL |
| Models, DB, & migrations | [`src/main/models/`](../../src/main/models/), [`src/main/db/`](../../src/main/db/), [`src/main/alembic/`](../../src/main/alembic/) | SQLAlchemy async ORM, PostgreSQL async sessions, and explicit Alembic schema migrations | PostgreSQL + PostGIS + pgvector (`docker/postgres/`) |
| Config & telemetry | [`src/main/config/`](../../src/main/config/), [`src/main/telemetry/`](../../src/main/telemetry/), [`config/`](../../config/) | Runtime `Settings` (`.env` / `~/secrets/.{ENV}.env`), structured `structlog` logging, optional OpenTelemetry wiring, and YAML/JSON source & policy configs | Environment variables, `config/` |
| Agentic CI & operator scripts | `tools/`, `justfile`, [`scripts/`](../../scripts/) | Local hermetic gate (`just gate`), landing (`just land`), cold watcher (`tools/watch-main`), staging/packaging, exact-head local gate runner, and refresh/build/publish scripts | Git worktrees, `uv`, Node/npm, PostgreSQL |
| Verification suites | [`src/test/`](../../src/test/), [`web/test/`](../../web/test/), [`web/journeys/`](../../web/journeys/) | Python pytest suites, golden fixtures, and `web/` unit, journey, budget, and trace checks | Isolated per-run test DBs, synthetic city fixtures |

## Boundary Notes

- `web/src/core/` owns pure domain state, search, URL encoding, evidence rules, and loaders with zero React, MapLibre, or DOM imports (enforced by `web/eslint.config.js` and `tools/ci_lib.py`).
- `src/main/home_products/` operates strictly offline from exported datasets and pinned assets; it never imports SQLAlchemy or opens a database connection.
- `src/main/application/` owns typed read queries consumed by `src/main/public_export/`.
- Offline build and publish entry points are anchored in [`src/main/geodata/__main__.py`](../../src/main/geodata/__main__.py), [`src/main/public_export/__main__.py`](../../src/main/public_export/__main__.py), [`src/main/home_products/__main__.py`](../../src/main/home_products/__main__.py), [`scripts/build_map_site.sh`](../../scripts/build_map_site.sh), and [`scripts/refresh_and_publish.sh`](../../scripts/refresh_and_publish.sh).
- Anonymous public priorities, saved places, comparison state, and shareable views stay browser-local.
- `config/` and `openspec/` are live operational contracts, not passive documentation.
