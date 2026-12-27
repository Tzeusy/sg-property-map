# GEMINI.md

Navigation entry point for Gemini agents in `Tzeusy/sg-property-map` (Property Agent). Normative
truth lives in the five-pillar corpus (`about/` + `openspec/`), not here.

## Read Before Changing Anything

1. Read [`AGENTS.md`](AGENTS.md) for mandatory API Key Security, Scraping Safety, and Local
   Quality Gates rules.
2. Route through the `doctrine` superskill (`.gemini/skills/doctrine/SKILL.md`, symlinked to
   `.claude/skills/doctrine/SKILL.md`) and load **only** the pillar your task needs:
   - `heart-and-soul` (`about/heart-and-soul/`) — doctrine, north star, non-goals, V1 scope
   - `legends-and-lore` (`about/legends-and-lore/`) — accepted RFCs (`0001`–`0003`, `0005`)
   - `spec-and-spine` (`openspec/`) — capability specs and active deltas
   - `lay-and-land` (`about/lay-and-land/`) — component, data-flow, deployment, integration maps
   - `craft-and-care` (`about/craft-and-care/`) — project-specific `agentic-ci` and quality bar
3. Check active `openspec/changes/` before relying on a main spec. Report drift rather than
   silently picking an interpretation.

## Product Orientation

Property Agent is a pure static-map Singapore housing-price and preference research system
(Sale and Rent transaction evidence, place quality, browser-local priorities, provenance,
dataset catalog, and canonical-property comparison — no accounts, live listings, alerts,
backend HTTP servers, or marketplace referrals).

PostgreSQL is the durable offline analytical system of record; anonymous public preferences,
saved places, and comparison state remain browser-local. See
[`vision.md`](about/heart-and-soul/vision.md), [`v1.md`](about/heart-and-soul/v1.md), and
[`RFC 0001`](about/legends-and-lore/rfcs/0001-system-runtime-topology.md).

## Pipeline & Runtime Ownership

| Role | Ownership boundary |
| --- | --- |
| PostgreSQL (`docker-compose.yml`, `docker/postgres/Dockerfile`) | Sole stateful runtime dependency storing official transactions, canonical properties, geodata, and provenance |
| Offline ingestion (`src/main/collectors/`, `src/main/geodata/`) | Source-safe URA, HDB, OneMap, LTA DataMall, data.gov.sg, Wikipedia, and `basemap_places` refresh |
| Static export (`src/main/public_export/`, `src/main/application/`) | Contract-validated revisioned dataset export from PostgreSQL into `build/static-public-map/` |
| Home products & map site (`src/main/home_products/`, `web/`) | Database-free columnar compilation, pinned Protomaps/OSM basemap & fonts, budget checks, and MapLibre/PMTiles build (`build/map-site/`) |
| Operator publication (`scripts/refresh_and_publish.sh`, `scripts/publish_static_public_to_repo.sh`) | Explicit `map-site-check` verification and push to GitHub Pages (`Tzeusy/sg-property-map` `gh-pages`) |
| Local `agentic-ci` (`tools/`, `justfile`) | Hermetic merge gate (`just gate`), trailer-enforced landing (`just land`), staging, packaging, and cold `tools/watch-main` |

## Stack & Common Commands

- Python 3.12 (`uv`, Pydantic, SQLAlchemy async, `asyncpg`, Alembic, PostGIS, pgvector, `pyproj`, `pyshp`, `shapely`, `pmtiles`, `ruff`, `ty`, `pytest`)
- `web/` (MapLibre GL + PMTiles + React 19 + TypeScript + Vite + Vitest + Playwright) and `src/main/home_products/`

```bash
uv sync && docker compose up -d postgres
uv run alembic upgrade head             # Apply PostgreSQL migrations
uv run geo-baseline-load --dataset all  # Refresh official geodata baselines
uv run home-products-build --help       # Offline columnar home products
npm --prefix web run gate               # Static map gate
just gate                               # Repository local hermetic gate (tools/gate)
just land                               # Rebase, gate, attach trailers, land to main
```

Entry points live in [`pyproject.toml`](pyproject.toml); procedures live in
[`docs/SETUP_GUIDE.md`](docs/SETUP_GUIDE.md), [`docs/OPERATOR_RUNBOOK.md`](docs/OPERATOR_RUNBOOK.md),
and [`docs/CI_QUALITY_GATES.md`](docs/CI_QUALITY_GATES.md).

## Verification & Handoff

`main` is not production-sensitive; landing deploys nothing, and public release to `gh-pages`
is a separate operator command (`scripts/refresh_and_publish.sh`). Select risk-scaled evidence via
[`about/craft-and-care/testing-and-verification.md`](about/craft-and-care/testing-and-verification.md).
GitHub Actions is manual and advisory only. Follow [`AGENTS.md`](AGENTS.md) for commit hygiene
and landing/pushing.
