---
name: lay-and-land
description: >
  Load Property Agent's topology maps to locate where web/, src/main/home_products/,
  src/main/public_export/, src/main/{collectors,geodata,services,application}/, tools/, and
  docker/postgres live, how data flows from PostgreSQL to GitHub Pages, and what owns each stage.
---

# System Topology — Lay and Land

`about/lay-and-land/` maps repository components, offline data flows, local runtime and
GitHub Pages publication ownership, dependencies, and cross-subsystem integration seams. Load
only the map your task needs.

## Map Index

| File | Read when... | Key content |
|---|---|---|
| `about/lay-and-land/README.md` | Orienting to the topology pillar | Reading order and authority boundary |
| `about/lay-and-land/components.md` | Finding component owners and code seams | `web/`, `src/main/{collectors,geodata,services,application,public_export,home_products,db,alembic,models,heatmap,config,telemetry}/`, `tools/` + `justfile` |
| `about/lay-and-land/data-flow.md` | Tracing ingestion, export, site assembly, or gate flows | Official ingestion -> PostgreSQL -> `public_export` -> `home_products` -> `web/` -> `Tzeusy/sg-property-map` (`gh-pages`) |
| `about/lay-and-land/deployment.md` | Changing local DB, offline CLI, or release ownership | Local PostgreSQL (`docker-compose.yml`), offline CLIs, `scripts/refresh_and_publish.sh`, GitHub Pages rollback |
| `about/lay-and-land/dependencies.md` | Checking dependency direction or external libraries | Substrate-to-surface layering; MapLibre/PMTiles (`web/`), offline Python/geospatial, PostgreSQL stack |
| `about/lay-and-land/integration.md` | Changing database, query, export, home-product, or gate seams | PostgreSQL, `src/main/application/`, static manifest, columnar home products, `agentic-ci`, OpenSpec |

## Key Boundaries

1. `web/` (MapLibre GL + PMTiles) consumes `src/main/home_products/` columnar outputs compiled
   offline without a database; `web/src/core/` stays pure with zero React/MapLibre/DOM imports.
2. PostgreSQL (`docker/postgres/`) is the sole stateful runtime dependency; there is no live
   HTTP API server, scheduler process, chat bot, or Kubernetes cluster.
3. `tools/` + `justfile` own local hermetic `agentic-ci` gates and landing; `main` landing
   deploys nothing — GitHub Pages publication is always an explicit operator command.

## Related Pillars

| Need | Subskill |
|---|---|
| Why a boundary exists | [heart-and-soul](../heart-and-soul/SKILL.md) |
| Accepted design contract for a seam | [legends-and-lore](../legends-and-lore/SKILL.md) |
| Normative capability requirements | [spec-and-spine](../spec-and-spine/SKILL.md) |
| Execution and gate discipline | [craft-and-care](../craft-and-care/SKILL.md) |
