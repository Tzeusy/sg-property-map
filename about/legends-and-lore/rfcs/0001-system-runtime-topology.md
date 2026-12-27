# RFC 0001: System Runtime Topology

**Status:** Accepted  
**Author:** Codex  
**Date:** 2026-04-08

## Summary

Property Agent is organized around a PostgreSQL (PostGIS + pgvector) analytical database and an explicit offline pipeline that refreshes official Singapore housing and geodata sources, exports revisioned datasets, builds database-free columnar home products and pinned map assets, and publishes a static MapLibre GL + PMTiles bundle to GitHub Pages. There is no long-running HTTP API server, recurring in-cluster scheduler, chat bot, or Kubernetes cluster.

## Motivation

The repository solves a domain where official transaction history, canonical properties, and geodata must support reproducible price/place analysis and parity-verified static publication. Separating durable storage from offline ingestion, dataset export, product compilation, and static hosting keeps every artifact traceable and avoids operational coupling to always-on application servers. Anonymous public preferences, saved places, and comparison state remain browser-local and stay outside the shared analytical record.

This RFC formalizes a practical static-map shape:

- a durable PostgreSQL analytical core
- explicit offline operator and CI pipeline stages
- a read-only static web bundle (`web/`) served directly from GitHub Pages with zero backend dependency

## Design

### Core runtime roles

1. **PostgreSQL analytical database**
   Runs locally via Docker Compose (`docker-compose.yml`, `docker/postgres/Dockerfile`) with PostGIS, pgvector, and `pg_trgm`, evolved solely through explicit Alembic migrations.

2. **Offline official & geodata collectors**
   Fetch official URA, HDB, OneMap, LTA DataMall, data.gov.sg, and basemap/OSM inputs under source-safety guardrails, normalize payloads, and persist durable records (`src/main/collectors/`, `src/main/geodata/`).

3. **Database-backed domain services and application queries**
   Reconcile canonical properties, compute accessibility and price aggregations, and expose framework-neutral typed read queries (`src/main/services/`, `src/main/application/`).

4. **Static export and offline home-product builders**
   `src/main/public_export/` writes immutable, contract-validated revisioned datasets from PostgreSQL; `src/main/home_products/` compiles those exported datasets plus pinned Protomaps/OSM basemap and font assets into columnar home products without opening a database connection.

5. **Static public map (`web/`) and GitHub Pages host**
   The Vite-built MapLibre GL + PMTiles bundle serves anonymous Sale/Rent exploration, place signals, priority match, comparison, and the dataset catalog purely from static files published on the `gh-pages` branch of `Tzeusy/sg-property-map`.

6. **Local `agentic-ci` verification and landing tooling**
   `tools/` and `justfile` enforce offline hermetic gating (`just gate`), trailer-checked landing (`just land`), and independent cold verification (`tools/watch-main`).

### Shared backbone

PostgreSQL is the analytical system of record for:

- official URA and HDB transactions
- canonical properties, geocodes, geodata, amenities, transit, and road geometry
- precomputed accessibility signals and provenance metadata
- publication export metadata and operational refresh records

### Boundaries

- No long-running HTTP API, recurring scheduler process, chat bot, or Kubernetes workload runs in this repository.
- Static map artifacts are derived through explicit offline export, build, budget, and verification commands (`scripts/refresh_and_publish.sh`, `scripts/build_map_site.sh`, `scripts/publish_static_public_to_repo.sh`).
- `src/main/home_products/` and `web/` never open database connections or require runtime credentials.
- Anonymous priorities, saved places, comparison context, and shareable view state stay browser-local.
- Delivery surfaces present sourced evidence and analysis; negotiation, legal or financing advice, and final transaction execution remain human responsibilities.
- Landing commits to `main` deploys nothing; GitHub Pages publication is always an explicit operator command.

## Doctrine Alignment and Sources

This accepted topology implements the non-negotiable rules in
[`vision.md`](../../heart-and-soul/vision.md#non-negotiable-rules): PostgreSQL
remains the durable analytical source of truth (rule 1), transactional judgment
and execution remain human responsibilities (rule 3), operator secrets stay
explicitly owned outside static bundles (rule 5), one analytical fact model
powers export datasets, columnar products, and the static map (rule 6), and
runtime-boundary changes remain spec-driven (rule 7). The structural posture
follows [`architecture.md`](../../heart-and-soul/architecture.md) and
[`v1.md`](../../heart-and-soul/v1.md).

## Integration

Related specs and docs:

- `openspec/specs/data-model/spec.md`
- `openspec/specs/static-map-publish/spec.md`
- `openspec/specs/property-map-data-products/spec.md`
- `openspec/specs/agentic-ci/spec.md`
- `about/lay-and-land/components.md`
- `about/lay-and-land/deployment.md`

## Alternatives Considered

### Always-on HTTP API and Kubernetes cluster for the public map

Rejected because the public product is read-only, anonymous, and updated on a monthly official-data cadence; operating live backend servers and cluster manifests adds availability risk and maintenance overhead without improving public evidence quality.

### Frontend-first architecture with browser-owned analytical truth

Rejected because the domain depends on durable multi-year transaction history, canonical property reconciliation, and reproducible offline verification.

## V1 Scope

Accepted for v1:

- PostgreSQL + PostGIS + pgvector local analytical database
- offline official transaction and geodata refresh CLIs
- staged `public_export` -> `home_products` -> `web/` static site assembly and verification
- explicit operator GitHub Pages publication and local hermetic `agentic-ci` tooling

Deferred:

- always-on public API servers or managed cluster deployments
- real-time streaming ingestion that bypasses PostgreSQL persistence
