# Operator Runbook

Dependency update cadence, vulnerability/license thresholds, compatibility holds, and
local reproduction commands are maintained in [Dependency and Supply-Chain Policy](SUPPLY_CHAIN.md).
Local environment setup and PostgreSQL migrations live in [Setup Guide](SETUP_GUIDE.md).
Operator API credentials and non-disclosure rules live in [Operator Credentials and Secrets](API_SECRETS.md).

## Operating Model

Property Agent runs as a pure static-map repository:

- **PostgreSQL + PostGIS + pgvector** (`docker-compose.yml`, port `54321`) is the sole stateful runtime dependency.
- **No long-running HTTP API, scheduler process, chat bot, or Kubernetes cluster** operates in this repository.
- **Public publication** (`https://tze.how/sg-property-map/`) is an explicit operator command that refreshes official sources, builds `build/map-site/`, runs `uv run map-site-check`, and pushes verified static artifacts to the `gh-pages` branch of `Tzeusy/sg-property-map`.
- **Landing commits on `main`** via `just land` deploys nothing.

## End-to-End Refresh and Publish (`scripts/refresh_and_publish.sh`)

Run the canonical five-phase operator workflow from the repository root:

```bash
# Dry run: refresh, export, assemble build/map-site, and run map-site-check without pushing
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh --dry-run

# Full run: verify and push build/map-site to Tzeusy/sg-property-map (gh-pages)
DATABASE_URL='postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent' \
  scripts/refresh_and_publish.sh
```

### Five Phases

1. **Phase 1 — Official transaction ingestion (URA + HDB)**:
   - Syncs URA `sale` and `rental` transactions using `URA_API_ACCESS_KEY` (fails fast unless `--allow-stale-ura` is explicitly passed).
   - Syncs HDB `resale` (`d_8b84c4ee58e3cfc0ece0d773c8ca6abc`) and `rental` (`d_c9f57187485a850908655db0e8cfe651`) datasets from `data.gov.sg`.
2. **Phase 2 — Pinned map assets & geodata baseline ingestion**:
   - Runs `uv run map-assets-refresh --out build/map-assets` first so Protomaps/OSM basemap extracts and pinned fonts are current before extracting OpenStreetMap parks and supermarkets (`basemap_places`).
   - Runs `uv run geo-baseline-load --dataset all` to ingest LTA DataMall bus stops/routes/services, committed LTA train-station shapefiles, data.gov.sg amenities, Wikipedia reference lists, and road geometry.
3. **Phase 3 — Staged static dataset export**:
   - Exports all PostgreSQL datasets into `build/static-public-map.staging` via `uv run public-map-export --output-dir build/static-public-map.staging --dataset all`, then atomically swaps into `build/static-public-map/`. A failed export leaves the prior export intact.
4. **Phase 4 — Static map site build (`scripts/build_map_site.sh`)**:
   - Installs locked `web/` dependencies (`npm ci`, skipped with `--skip-npm-ci`).
   - Compiles database-free columnar home products (`uv run --frozen home-products-build`) into a staged directory while keeping the previous data revision for open browser sessions.
   - Builds `web/dist/` with Vite at the inferred base path (`/sg-property-map/`).
   - Enforces compressed byte budgets (`node web/tools/budgets.mjs`), atomically promotes `build/map-site/homes/manifest.json`, and assembles `build/map-site/`.
5. **Phase 5 — Pre-publish verification & GitHub Pages push**:
   - `--dry-run`: runs `uv run map-site-check build/map-site --base <base>` and exits without pushing.
   - Publish mode: delegates to [`scripts/publish_static_public_to_repo.sh`](../scripts/publish_static_public_to_repo.sh) `--site build/map-site --target-repo <url> --target-branch <branch>`, which runs `uv run --frozen map-site-check`, syncs `build/map-site/` plus `static-public/README.md`, root `LICENSE`, and `.nojekyll`, commits, and pushes to the `gh-pages` branch of `Tzeusy/sg-property-map`.

### Useful Script Flags

| Flag | Effect |
| --- | --- |
| `--dry-run` | Run Phases 1–4 and `map-site-check`, stop before pushing |
| `--skip-ingest` | Skip Phases 1–2 (reuse existing PostgreSQL records) |
| `--skip-transactions` | Skip Phase 1 only (URA + HDB sync) |
| `--skip-geodata` | Skip Phase 2 geodata ingestion only |
| `--skip-assets` | Reuse existing `build/map-assets/` basemap and font files |
| `--skip-export` | Skip Phase 3 (reuse existing `build/static-public-map/`) |
| `--skip-npm-ci` | Skip `npm ci` in `web/` |
| `--allow-stale-ura` | Allow Phase 1 to proceed when `URA_API_ACCESS_KEY` is unset or URA fails |
| `--target-repo <url>` | Override destination repository (default: `https://github.com/Tzeusy/sg-property-map.git`) |
| `--target-branch <branch>` | Override destination GitHub Pages branch (default: `gh-pages`) |

### Publishing a Prebuilt Site (No Database Required)

When `build/map-site/` is already built and verified:

```bash
scripts/publish_static_public_to_repo.sh \
  --site build/map-site \
  --target-repo https://github.com/Tzeusy/sg-property-map.git \
  --target-branch gh-pages
```

## Individual Offline Operations

### Geodata Baseline Refresh

```bash
uv run geo-baseline-load --dataset all
uv run geo-baseline-load --dataset bus_stop
```

- LTA DataMall bus endpoints (`BusStops`, `BusRoutes`, `BusServices`) resolve `LTA_DATAMALL_API_KEY` from runtime settings (`Settings.lta_datamall_api_key`), run sequentially at `<= 1 req/sec`, and fall back to `fixture_json` on failure.
- Train stations read the committed shapefile under `config/geodata_baselines/raw/TrainStation_Aug2025/RapidTransitSystemStation.shp`.
- Parks and supermarkets read from the pinned basemap extract (`basemap_places`); `home-products-build` refuses any amenity list that drops below half the prior published count unless explicitly accepted by the operator.

### Export Verification & Contract Governance

```bash
uv run python scripts/check_static_export_contract_governance.py
uv run public-map-verify --output-dir build/static-public-map --check contract --check parity
```

### Pinned Map Assets & Site Build

```bash
uv run map-assets-refresh --out build/map-assets            # fetch only changed Protomaps build or fonts
uv run map-assets-refresh --out build/map-assets --build YYYYMMDD  # pin a specific Protomaps build
scripts/build_map_site.sh --source build/static-public-map --base /sg-property-map/
uv run map-site-check build/map-site --base /sg-property-map/
```

### Post-Release Live Verification

After GitHub Pages deploys the new commit, run the public journey subset against the live URL:

```bash
npm --prefix web run journeys -- --url https://tze.how/sg-property-map/
```

## Rollback Procedures

### Roll Back Published GitHub Pages Site

Revert the latest commit on the `gh-pages` branch of `Tzeusy/sg-property-map` and push `gh-pages` to restore the previous verified static bundle immediately.

### Roll Back Local Static Export Revision

If a `public_export` revision regresses before site assembly:

```bash
uv run public-map-export --output-dir build/static-public-map --rollback
# Optional explicit target:
uv run public-map-export --output-dir build/static-public-map --rollback --rollback-revision <revision_id>
uv run public-map-verify --output-dir build/static-public-map --check contract --check parity
```

## Source-Safety Guardrails

All official and open-data collectors obey [`AGENTS.md`](../AGENTS.md) and
[`RFC 0002`](../about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md):

- HDB collectors (`src/main/collectors/hdb.py`) enforce schema-contract checks (`schema_drift`), transient-only retries (`408`/`429`/`5xx`, base `1s`, `2x`, cap `60s`, max `5` attempts), and exponential cooldowns on repeated `429`/`403`.
- URA (`src/main/collectors/ura.py`) enforces bounded batch timeouts (`URA_SYNC_TIMEOUT_SECONDS`, default `1800s`) and transient-only retries.
- LTA DataMall pagination runs strictly sequentially at `<= 1 req/sec`.
- `map-assets-refresh` downloads basemap extracts and fonts only when the upstream build or pinned version changes, and keeps the last verified extract on fetch or integrity failure.

## Structured Logging and Telemetry

Application logging is initialized by `setup_logging()` (`src/main/config/logging.py`), attaching a `structlog` formatter on `stderr`. Set `ENVIRONMENT=production` for NDJSON output and `ENABLE_TELEMETRY=true` with `OTEL_EXPORTER_OTLP_ENDPOINT` to attach additive OTLP export. Never print or log credential values.

## Troubleshooting

- **`URA_API_ACCESS_KEY is required`**: Set `URA_API_ACCESS_KEY` in `~/secrets/.{ENVIRONMENT}.env` or `.env`, or pass `--allow-stale-ura` if intentionally reusing existing URA data.
- **Basemap/font hash mismatch during `home-products-build` or `map-site-check`**: Run `uv run map-assets-refresh --out build/map-assets` to reconcile `build/map-assets/assets.json`, then rebuild with `scripts/build_map_site.sh`.
- **Amenity shrinkage refusal**: Inspect the upstream source count reported in the error before deciding whether to keep the previous list or accept the smaller count.
- **Budget check failure (`web/tools/budgets.mjs`)**: Inspect the reported artifact size vs. `web/budgets.json` cap (`shell <= 100 KiB`, `engine <= 450 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1.25 MiB`, single-home transactions `<= 64 KiB`).
