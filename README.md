# Singapore Property Map — Tze's HouseHunt

<p align="center">
  <a href="https://tze.how/sg-property-map/">
    <img src="https://img.shields.io/badge/Live_Site-tze.how-0ea5e9?style=for-the-badge" alt="Live Site" />
  </a>
  <a href="https://tze.how/blog/property-hunt">
    <img src="https://img.shields.io/badge/Blog_Post-tze.how-f97316?style=for-the-badge" alt="Blog Post" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-GPL_v3.0-22c55e?style=for-the-badge" alt="License: GNU GPL v3.0" />
  </a>
</p>

An anonymous, static Singapore housing-price and preference research map built from official URA
and HDB transaction records, OneMap/LTA transit and school datasets, and OpenStreetMap/Protomaps
building footprints and amenities. This repository (`Tzeusy/sg-property-map`) holds the full
source code, offline PostgreSQL data pipeline, and static MapLibre GL + PMTiles app on `main`,
and publishes the verified static site to `gh-pages` at
[tze.how/sg-property-map](https://tze.how/sg-property-map/).

## Feature Highlights

- **Sale & Rent transaction evidence** — official URA private residential and HDB resale/rental
  transactions mapped across PSF, typical price/rent, `PSF / lease yr`, 12-month change, gross
  yield, remaining lease, station distance, and personal match.
- **Post-filter unit medians** — filtering by floor area recomputes per-building medians across
  matching unit sizes before applying rent, price, or PSF bounds.
- **Self-hosted Protomaps/OSM vector basemap & 3D buildings** — Singapore PMTiles over HTTP
  Range requests, pinned fonts, hex aggregations, individual homes, and matched multi-tower 3D
  building footprints with zero third-party tile keys.
- **Facilities overlays & 1 km `Locate` pins** — MRT/LRT lines and stations, named primary
  schools, hawker centres, supermarkets, parks, malls, hospitals, sports facilities, and police
  stations, plus 1 km proximity pins around any inspected home.
- **Red–Green & colour-blind-safe palettes** — switchable map colour ramps with explicit scale
  legends and caveats for approximate or unverified locations.
- **Table CSV export & pop-out analytical workbench** — inspect filtered homes and transactions
  in an interactive table, export CSVs, or open a dedicated pop-out analytical workbench.
- **Compare & 22-dataset Data Catalog** — side-by-side home and area comparison with trade-off
  scatter charts, plus a searchable, CSV-exportable 22-dataset Data Catalog documenting every
  source, period, sample size, and caveat.
- **Zero accounts, zero trackers, zero backend API** — all personal priorities, saved places,
  and comparison state stay browser-local; shareable URLs reproduce views without leaking
  private saved places by default.

## Architecture

```mermaid
flowchart LR
    Sources["Official & Open Sources\n(URA, HDB, OneMap, LTA, data.gov.sg, OSM)"] --> DB["PostgreSQL + PostGIS\n(docker-compose.yml)"]
    DB --> Export["public-map-export\n(build/static-public-map/)"]
    Export --> Products["home-products-build\n(DB-free columnar products + PMTiles)"]
    Products --> Web["web/ static bundle\n(Vite + MapLibre GL + budgets.mjs)"]
    Web --> Pages["gh-pages\n(https://tze.how/sg-property-map/)"]
```

### Pipeline Stages

1. **Ingest** — refresh official URA sale/rental transactions, HDB resale/rental datasets,
   hash-pinned Protomaps basemap & fonts (`uv run map-assets-refresh`), and official/open
   geodata (`uv run geo-baseline-load --dataset all`) into PostgreSQL.
2. **Export** — run `uv run public-map-export` to write contract-validated, immutable revisioned
   datasets into `build/static-public-map/`.
3. **Compile & Build** — run `scripts/build_map_site.sh` to compile database-free columnar home
   products (`src/main/home_products/`), build `web/` with Vite, and enforce compressed transfer
   budgets (`web/tools/budgets.mjs`).
4. **Verify & Publish** — run `uv run map-site-check` and publish the verified `build/map-site/`
   bundle to `gh-pages` via `scripts/publish_static_public_to_repo.sh`. Landing commits on `main`
   deploys nothing; public release is always an explicit operator command.

## Quickstarts

### Prerequisites

- **Node.js 22+** and `npm` (frontend & OpenSpec validation)
- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/) (offline pipeline & home-product builder)
- **Docker** with Docker Compose (local PostgreSQL + PostGIS + pgvector for the full data pipeline)
- **`just`** and Linux `bubblewrap` (`bwrap`) for hermetic local `just gate` runs

### (a) Frontend Development with Synthetic City (No Database Required)

Develop and test the interactive MapLibre GL application offline using the built-in synthetic
city fixture:

```bash
uv sync
npm --prefix web ci
npm --prefix web run city
ln -sfn ../.out/city web/public/homes   # local dev symlink (gitignored)
npm --prefix web run dev
```

### (b) Full Data Pipeline with Local PostgreSQL

```bash
# 1. Start local PostgreSQL + PostGIS + pgvector (built from docker/postgres/Dockerfile, port 54321)
docker compose up -d postgres

# 2. Install Python dependencies and apply explicit Alembic migrations
uv sync
uv run alembic upgrade head

# 3. Configure operator API keys (copy .env.example to .env; never commit secrets)
cp .env.example .env

# 4. Dry run: ingest official sources, export, assemble build/map-site, and run map-site-check
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh --dry-run

# 5. Publish verified build/map-site to gh-pages on Tzeusy/sg-property-map
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh
```

See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md), [docs/API_SECRETS.md](docs/API_SECRETS.md), and
[docs/OPERATOR_RUNBOOK.md](docs/OPERATOR_RUNBOOK.md) for credential details and rollback steps.

### (c) Quality Gates

```bash
just gate                   # Unified local hermetic gate (offline bwrap sandbox)
npm --prefix web run gate   # Static map lint, typecheck, build, unit, journey, trace & budget gate
just shape-scan             # Five-pillar project shape & strict OpenSpec traceability check
```

See [docs/CI_QUALITY_GATES.md](docs/CI_QUALITY_GATES.md) for `just land`, `tools/watch-main`,
and exact-head PostgreSQL verification (`scripts/run_local_quality_gates.py`).

## Repository Layout

- **`main` branch** — full source repository, ingestion pipeline, tests, specs, and docs.
- **`gh-pages` branch** — verified static-site release bundle served at
  [tze.how/sg-property-map](https://tze.how/sg-property-map/).

```text
src/
  main/
    alembic/         Explicit PostgreSQL schema migrations
    application/     Framework-neutral typed read queries consumed by public_export
    collectors/      Source-safe URA and HDB transaction collectors
    config/          Settings (.env / ~/secrets/.{ENV}.env) and structlog setup
    db/              Async PostgreSQL sessions and initialization
    geodata/         Official/open geodata ingestion, normalization, and publication
    heatmap/         Shared heatmap filter semantics
    home_products/   DB-free columnar home-product compiler and basemap/font asset manager
    models/          SQLAlchemy ORM models and Pydantic schemas
    public_export/   Revisioned static dataset export, contract governance, and parity verifier
    services/        Analytical services (canonical properties, geocoding, accessibility, PSF)
    telemetry/       Optional OpenTelemetry instrumentation
  test/              Backend & contract test suites
web/                 Static MapLibre GL + PMTiles app, synthetic city, journeys, and web/tools/
tools/, justfile     Local hermetic agentic-ci gate, landing, cold watcher, staging, and packaging
scripts/             Local quality gates, spec/shape/supply-chain checks, build & publish scripts
about/, openspec/    Five-pillar project doctrine, RFCs, topology, standards, and OpenSpec corpus
config/, docker/     Source/policy/scoring configs and PostgreSQL container Dockerfile
docs/                Setup guide, operator runbook, quality gates, supply-chain, and ingestion docs
static-public/       Static README template published alongside gh-pages builds
```

## Official Data Sources & Attribution

This project aggregates and derives views from official Singapore government open data and open
cartographic sources:

- **Urban Redevelopment Authority (URA)** — private residential sale and rental transaction
  records via the URA Data Service API.
- **Housing & Development Board (HDB) & data.gov.sg** — HDB resale flat prices, HDB rental
  records, MOE schools, ECDA preschools/childcare, hawker centres, sports facilities, and police
  stations under the [Singapore Open Data Licence](https://data.gov.sg/open-data-licence).
- **Singapore Land Authority (OneMap)** — address geocoding and coordinate resolution.
- **Land Transport Authority (LTA DataMall)** — MRT/LRT train station shapefiles, bus stops,
  bus routes, and bus services.
- **OpenStreetMap & Protomaps** — self-hosted Singapore vector basemap tiles, building
  footprints, parks, and supermarkets (`© OpenStreetMap contributors`, ODbL).

## Supporting Documentation

- [about/README.md](about/README.md) — five-pillar project doctrine, RFCs, topology, and standards
- [web/README.md](web/README.md) — static map development, agent probe, budgets, and site build
- [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) — local setup, PostgreSQL migrations, and env vars
- [docs/OPERATOR_RUNBOOK.md](docs/OPERATOR_RUNBOOK.md) — end-to-end refresh, build, publish, and rollback
- [docs/CI_QUALITY_GATES.md](docs/CI_QUALITY_GATES.md) — `agentic-ci` local gates and governance trailers
- [docs/SUPPLY_CHAIN.md](docs/SUPPLY_CHAIN.md) — dependency locking, vulnerability, and license policy
- [docs/API_SECRETS.md](docs/API_SECRETS.md) — operator API credentials and non-disclosure rules
- [docs/data-model.md](docs/data-model.md) — PostgreSQL analytical schema reference

## License

This project is licensed under the [GNU General Public License v3.0](LICENSE).
