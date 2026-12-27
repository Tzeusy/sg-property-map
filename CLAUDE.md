# CLAUDE.md

Guidance for Claude Code working in the `Tzeusy/sg-property-map` (Property Agent) repository.
Read `AGENTS.md` first for mandatory API Key Security, Scraping Safety, and Local Quality Gates
rules.

## Project Overview

Property Agent is a pure static-map Singapore housing-price and preference research platform
centered on PostgreSQL (PostGIS + pgvector) as the offline analytical system of record. The
anonymous static map (`web/`) lets visitors explore Sale and Rent transaction evidence, place
quality, browser-local priorities, canonical-property comparison, and the dataset catalog
without accounts, live backend servers, or runtime credentials.

This is a greenfield repository; delete retired internal paths once callers migrate.

## Normative Knowledge (`doctrine` Superskill)

Do not guess project conventions from code alone. Route through
`.claude/skills/doctrine/SKILL.md` to load one pillar at a time:

- `heart-and-soul` (`about/heart-and-soul/`) — north star, non-goals, V1 boundary
- `legends-and-lore` (`about/legends-and-lore/`) — accepted RFCs (`0001`–`0003`, `0005`)
- `spec-and-spine` (`openspec/`) — capability specs and active deltas
- `lay-and-land` (`about/lay-and-land/`) — component, data-flow, deployment, integration maps
- `craft-and-care` (`about/craft-and-care/`) — project-specific quality, `agentic-ci`, and review bar

## Tech Stack & Pipeline Topology (RFC 0001 & RFC 0003)

- **Python offline pipeline**: Python 3.12, `uv`, Pydantic, SQLAlchemy async + `asyncpg`,
  Alembic, PostgreSQL (PostGIS + pgvector + `pg_trgm`), `httpx`, `pyproj`, `pyshp`, `shapely`,
  `pmtiles`, `mapbox-vector-tile`, `structlog`, OpenTelemetry, `ruff`, `ty`.
- **Static map (`web/`)**: React 19, TypeScript, Vite, MapLibre GL, PMTiles, Vitest, Playwright.
- **Home products (`src/main/home_products/`)**: database-free columnar builder + hash-pinned
  Protomaps/OSM basemap and font asset refresh.
- **Local `agentic-ci` (`tools/`, `justfile`)**: hermetic gate (`just gate`), trailer-enforced
  landing (`just land`), cold watcher (`tools/watch-main`), staging (`just stage`), and packaging.
- **No live backend servers**: PostgreSQL (`docker-compose.yml`) is the sole stateful runtime
  dependency; site publication pushes verified static artifacts from `main` to the `gh-pages`
  branch of `Tzeusy/sg-property-map` (`https://tze.how/sg-property-map/`).

## Common Commands

```bash
uv sync                                       # Sync locked Python deps
docker compose up -d postgres                 # Start PostgreSQL+PostGIS+pgvector (port 54321)
uv run alembic upgrade head                   # Apply PostgreSQL migrations
uv run geo-baseline-load --dataset all        # Refresh official & open geodata baselines
uv run public-map-export --output-dir build/static-public-map --dataset all
uv run map-assets-refresh --out build/map-assets
uv run home-products-build --help             # Build columnar home products (DB-free)
uv run map-site-check --help                  # Verify assembled build/map-site bundle
uv run ruff check . && uv run ty check        # Python lint and typecheck
uv run pytest                                 # Backend tests

npm --prefix web run city                     # Build synthetic city fixtures
npm --prefix web run gate                     # Static map hermetic gate
just gate                                     # Repository hermetic gate (tools/gate)
just land                                     # Rebase, gate, add trailers, land to main
```

Authoritative script entry points live in `pyproject.toml` (`[project.scripts]`). Exact-head
local gate details live in `docs/CI_QUALITY_GATES.md`; GitHub Pages publication
(`scripts/refresh_and_publish.sh`) is an explicit operator command — landing on `main` deploys nothing.

## Repository Layout

```text
src/main/
  alembic/           # Explicit PostgreSQL schema migrations
  application/       # Framework-neutral typed read queries consumed by public_export
  collectors/        # Source-safe official URA and HDB transaction collectors
  config/            # Settings (.env / ~/secrets/.{ENV}.env) and structlog setup
  db/                # Async PostgreSQL session management and initialization
  geodata/           # Baseline geodata ingestion, normalization, and publication
  heatmap/           # Shared heatmap filter semantics (filter_semantics.shared.json)
  home_products/     # DB-free columnar home-product compiler and basemap/font asset manager
  models/            # SQLAlchemy ORM models and Pydantic schemas
  public_export/     # Revisioned static dataset export, contract snapshot governance, parity verification
  services/          # Core analytics (PSF, accessibility, geocoding, canonical properties)
  telemetry/         # Optional OpenTelemetry setup
src/test/            # Python test suite and synthetic fixtures
web/                 # Static MapLibre GL + PMTiles map (src/{core,map,ui,agent}/, fixtures/city/, journeys/, tools/)
tools/, justfile     # agentic-ci local gate, landing, watch-main, staging, and packaging
scripts/             # Local quality gates, spec/shape/contract checks, site build, and publish scripts
about/, openspec/    # Five-pillar project shape and OpenSpec capability corpus
config/, docker/     # Source/scoring/policy configs and PostgreSQL Docker image
docs/, static-public/ # Operational guides, ingestion docs, and gh-pages README template
```

## Database, Testing, & Python Conventions

- PostgreSQL is the only supported backend; manage schema via `uv run alembic revision --autogenerate`
  and `uv run alembic upgrade head`. Never reintroduce `Base.metadata.create_all()`.
- Tests (`src/test/`) use fixtures from `src/test/conftest.py` and isolated per-run databases.
  No skipped tests, `xfail` masks, retries, fixed ports, or wall-clock timing assertions inside gates.
- Python idioms: `datetime.now(UTC)` (never `utcnow`), alphabetically sorted `__all__` (`RUF022`),
  `# noqa: B027` for intentional empty ABC hooks. Test naming: `test_<module>.py`.
- `web/src/core/` must stay pure TypeScript (no React, MapLibre, or DOM imports); `src/main/home_products/`
  must stay database-free (no SQLAlchemy or `main.db` imports).

## Mandatory Safety & Issue Tracking

- **Secrets (`AGENTS.md`)**: never print, log, commit, or place API keys/tokens in prompts or context.
- **Scraping safety (`AGENTS.md`)**: respect source limits (`<= 0.5 req/s` HTML, `<= 1 req/s` API,
  concurrency `<= 2`, bounded jittered retries, `429`/`403` cooldown, caching, PR impact note).
- **Issue tracking**: track work in GitHub Issues on `Tzeusy/sg-property-map` (or an optional
  gitignored local `.beads/` workspace); never commit `.beads/` state or markdown TODO lists.
- **Completion**: verify with `just gate` / `scripts/run_local_quality_gates.py`,
  and land/push cleanly (`just land` or `git push`) unless a task explicitly says not to push.
