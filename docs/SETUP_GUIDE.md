# Setup Guide

This guide covers local developer and operator setup for Property Agent's PostgreSQL
analytical database, offline ingestion/export/product CLIs, static map (`web/`), and local
`agentic-ci` gates.

## Prerequisites

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 22+** and `npm` (for `web/` and OpenSpec CLI)
- **Docker** with Docker Compose (for local PostgreSQL + PostGIS + pgvector)
- **`just`** (for `just gate` and `just land`)
- **Linux `bubblewrap` (`bwrap`)** for offline hermetic `just gate` execution

## 1. Install Dependencies and Start PostgreSQL

```bash
uv sync
docker compose up -d postgres
```

[`docker-compose.yml`](../docker-compose.yml) builds [`docker/postgres/Dockerfile`](../docker/postgres/Dockerfile)
with PostGIS, `pgvector`, and `pg_trgm`, listening on port `54321`.

Default local connection string:

```text
postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent
```

Apply all Alembic migrations explicitly (there is no `Base.metadata.create_all()` fallback):

```bash
uv run alembic upgrade head
```

## 2. Configure Environment Variables

Copy `.env.example` to `.env` (or place environment-specific credentials in
`~/secrets/.{ENVIRONMENT}.env`; `.env` takes precedence over `~/secrets/.{ENVIRONMENT}.env`,
and process environment variables take precedence over both).

Active runtime variables consumed by `Settings` (`src/main/config/settings.py`):

| Variable | Purpose | Required for |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL `asyncpg` connection URL | Ingestion, migrations, `public-map-export`, PostgreSQL tests |
| `URA_API_ACCESS_KEY` | URA Data Service private sale/rental API | Phase 1 URA sync (omit only with `--allow-stale-ura`) |
| `LTA_DATAMALL_API_KEY` | LTA DataMall `AccountKey` for bus stops/routes/services | Live LTA geodata refresh (falls back to `fixture_json` if unset) |
| `DATA_GOV_SG_API_KEY` | Optional higher rate-limit key for `data.gov.sg` | HDB and amenity dataset refresh |
| `ONEMAP_EMAIL`, `ONEMAP_PASSWORD` | OneMap geocoding authentication | Address geocoding (falls back to Nominatim if unset) |
| `URA_SYNC_TIMEOUT_SECONDS` | Per-dataset URA sync timeout (default `1800`) | Optional override |
| `LOG_LEVEL`, `ENVIRONMENT` | Logging verbosity (`INFO`) and output mode (`development`/`production`) | Optional |
| `ENABLE_TELEMETRY`, `OTEL_*` | Optional OpenTelemetry OTLP export (default `false`) | Optional |

See [Operator Credentials and Secrets](API_SECRETS.md) and [`AGENTS.md`](../AGENTS.md) for
mandatory non-disclosure rules. Never commit `.env` or print secret values into prompts, logs,
or fixtures.

## 3. Set Up the Static Map (`web/`)

The static map can be developed and tested completely offline using the synthetic city fixture
(no PostgreSQL instance or API keys required):

```bash
npm --prefix web ci
npm --prefix web run city                  # compiles web/fixtures/city/ via home-products-build
ln -sfn ../.out/city web/public/homes      # local dev symlink (gitignored; do not commit)
npm --prefix web run dev                   # Vite dev server
```

Run the interactive agent probe or map gate against the synthetic city:

```bash
npm --prefix web run build
npm --prefix web run probe
npm --prefix web run gate
```

## 4. Run Local Offline Pipeline Stages

With PostgreSQL running and credentials configured:

```bash
# Refresh pinned Protomaps vector basemap and fonts (fetches only if changed)
uv run map-assets-refresh --out build/map-assets

# Refresh geodata baselines (LTA, data.gov.sg, Wikipedia, basemap_places)
uv run geo-baseline-load --dataset all

# Export revisioned static datasets from PostgreSQL
uv run public-map-export --output-dir build/static-public-map --dataset all
uv run public-map-verify --output-dir build/static-public-map --check contract --check parity

# Assemble and verify the full static map site (no push)
scripts/build_map_site.sh --source build/static-public-map --base /sg-property-map/
uv run map-site-check build/map-site --base /sg-property-map/
```

For the full five-phase refresh, dry-run verification, and GitHub Pages publish workflow, see
[Operator Runbook](OPERATOR_RUNBOOK.md).

## 5. Run Verification Gates

```bash
# Offline hermetic merge gate (committed HEAD)
just gate

# Fast edit-loop tests
uv run ruff check .
uv run ty check
uv run pytest
npm --prefix web run test

# Exact-head PostgreSQL + supply-chain local gate report
uv run python scripts/run_local_quality_gates.py \
  --base-ref origin/main \
  --expect-head "$(git rev-parse HEAD)" \
  --report-json build/local-quality-gates/report.json
```

See [CI Quality Gates](CI_QUALITY_GATES.md) for `just land`, governance trailers, and
`tools/watch-main`.
