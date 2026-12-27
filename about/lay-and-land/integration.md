# Integration Map

This map summarizes the cross-subsystem contracts connecting Property Agent's database,
offline build pipeline, static map consumer, and local verification gates under
[`RFC 0001`](../legends-and-lore/rfcs/0001-system-runtime-topology.md),
[`RFC 0002`](../legends-and-lore/rfcs/0002-data-collection-and-normalization.md),
[`RFC 0003`](../legends-and-lore/rfcs/0003-static-public-publication-contract.md), and
[`RFC 0005`](../legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md).

## 1. PostgreSQL Analytical Contract

Official collectors (`src/main/collectors/`), geodata pipelines (`src/main/geodata/`), domain
services (`src/main/services/`), typed queries (`src/main/application/`), and static export
(`src/main/public_export/`) integrate through PostgreSQL + PostGIS + pgvector evolved strictly
through Alembic migrations (`src/main/alembic/`). Anonymous public priorities, saved places,
and comparison context remain browser-local and never cross into PostgreSQL.

## 2. Typed Application Query Contract (`src/main/application/`)

[`src/main/application/`](../../src/main/application/) exposes framework-neutral typed read
operations consumed by `src/main/public_export/`. Callers own the `AsyncSession` transaction
boundary; application queries own deterministic filtering, ordering, and framework-neutral
result models.

## 3. Static Publication & Home-Product Contracts (`public_export` -> `home_products` -> `web/`)

Two versioned artifact contracts keep the public map decoupled from PostgreSQL:

- **Revisioned static export store (`src/main/public_export/`)**: publishes immutable
  revisions, manifest contract IDs/versions validated against
  `src/main/public_export/static_export_contract_snapshot.json`, and browsable/geodata/accessibility
  datasets (`scripts/check_static_export_contract_governance.py`).
- **Columnar home products & pinned map assets (`src/main/home_products/` -> `web/`)**:
  `home-products-build` compiles verified static exports and building footprints offline into
  `home_index`, `home_signals`, `home_trends`, sharded `home_transactions`, `home_footprints`,
  and catalog tables, while `map-assets-refresh` pins Protomaps basemap PMTiles and fonts in
  hash-verified `build/map-assets/assets.json`. [`scripts/build_map_site.sh`](../../scripts/build_map_site.sh)
  assembles `build/map-site/` and enforces `web/tools/budgets.mjs`; `uv run map-site-check`
  independently validates hashes, base paths, and figure parity before publication via
  [`scripts/publish_static_public_to_repo.sh`](../../scripts/publish_static_public_to_repo.sh).
  Immutable semantic compatibility baselines live in `compatibility/v2.0.0/` and are verified by
  `tools/check_compat.py`.

## 4. Local Gate, Landing, and Agent Interface Contracts

- **Repository `agentic-ci` contract**: `just gate` (`tools/gate`) is the unified local
  hermetic merge gate; `just land` (`tools/land`) enforces rebase, gate, and governance
  trailers before updating `main`; `tools/watch-main` runs an independent cold second look.
- **Map agent interface**: `web/src/agent/` exposes `window.propertyMap` (`whenSettled()`,
  `report()`, `drawn()`), driven offline against the synthetic city by `web/tools/probe.mjs`,
  `journeys.mjs`, and `gate.mjs`, with direct-landing policy pinned in
  [`web/landing.json`](../../web/landing.json).

## 5. Operator Credential Boundary

Official data refresh reads operator-managed environment variables (`URA_API_ACCESS_KEY`,
`LTA_DATAMALL_API_KEY`, `DATA_GOV_SG_API_KEY`, `ONEMAP_EMAIL`, `ONEMAP_PASSWORD`) via
`Settings` (`~/secrets/.{ENVIRONMENT}.env` or `.env`). Published static builds, fixtures,
prompts, logs, and browser sessions carry zero credentials (`docs/API_SECRETS.md`).

## 6. OpenSpec & Project-Shape Traceability Contract

Observable behavior traces across:

- doctrine in [`about/heart-and-soul/`](../heart-and-soul/README.md)
- design contracts in [`about/legends-and-lore/`](../legends-and-lore/README.md)
- requirements in `openspec/specs/` and active `openspec/changes/`
- verified via `openspec validate --all --strict`, [`scripts/spec_trace_check.py`](../../scripts/spec_trace_check.py), [`scripts/check_project_shape.py`](../../scripts/check_project_shape.py), and [`web/requirements.json`](../../web/requirements.json)
