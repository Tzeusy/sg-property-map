# Dependency Map

This map defines the internal layering and external dependency categories governing Property
Agent under [`RFC 0005`](../legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md)
and `openspec/specs/`.

## Internal Dependency Direction

1. `config/`, `src/main/config/`, `src/main/telemetry/`, and `src/main/models/`, `src/main/db/`, `src/main/alembic/` define the substrate.
2. `src/main/collectors/`, `src/main/geodata/`, `src/main/heatmap/`, `src/main/services/`, and `src/main/application/` build ingestion, analytical, and typed read operations on that substrate.
3. `src/main/public_export/` adapts `application/` and `services/` into contract-governed revisioned static dataset exports.
4. `src/main/home_products/` transforms verified `public_export` datasets and pinned basemap/font assets into columnar home products offline with zero database dependency.
5. `web/` (MapLibre GL + PMTiles static app) sits at the outer consumer surface; `tools/` + `justfile` verify across all layers without runtime coupling.

```mermaid
flowchart LR
    Config["config/ & src/main/config/"] --> Models["models/, db/, alembic/"]
    Models --> Domain["collectors/, geodata/, heatmap/, services/, application/"]
    Domain --> Export["public_export/"]
    Export --> HomeProducts["home_products/ (DB-free offline build)"]
    HomeProducts --> Web["web/ (MapLibre GL + PMTiles static app)"]
```

## External Dependency Categories

| Category | Examples in repo | Role |
| --- | --- | --- |
| Persistence | PostgreSQL, PostGIS, pgvector, `pg_trgm`, SQLAlchemy async, `asyncpg`, Alembic | Analytical system of record and explicit schema evolution |
| Validation & config | Pydantic, `pydantic-settings`, PyYAML | Boundary schemas, export contract governance, and runtime `Settings` |
| Official & open collection | `httpx` | Source-safe URA, HDB, OneMap, LTA DataMall, data.gov.sg, and Wikipedia ingestion |
| Geospatial & home products | `pyproj`, `pyshp`, `shapely`, `mapbox-vector-tile`, `pmtiles`, `numpy` | Geodata normalization, building footprints, basemap extracts, and columnar home products |
| Static map (`web/`) | React 19, TypeScript, Vite, MapLibre GL, PMTiles, Vitest, Playwright | Static-only public map explorer, catalog, comparison, and synthetic-city test harness |
| Logging & observability | `structlog`, OpenTelemetry | Structured NDJSON/console logs and optional OTLP export |
| Supply-chain & local gates | `uv`, `ruff`, `ty`, `pytest`, `pip-audit`, `pip-licenses`, `justfile`, `tools/` | Hermetic verification, vulnerability/license policy, staging, and landing |

## Boundary Constraints

- Backend storage is PostgreSQL-first; no SQLite runtime fallbacks or `create_all()` shortcuts exist.
- Collection libraries are subordinate to the source-safety rules in [`AGENTS.md`](../../AGENTS.md) and [`RFC 0002`](../legends-and-lore/rfcs/0002-data-collection-and-normalization.md).
- `src/main/home_products/` and `web/` never import SQLAlchemy, database sessions, or HTTP server frameworks.
- `web/src/core/` never imports React, MapLibre, or DOM APIs (enforced by `web/eslint.config.js` and `tools/ci_lib.py`).
- Supply-chain policy (`config/dependency_policy.json`, `scripts/check_supply_chain_policy.py`) blocks known Python vulnerabilities, high/critical npm vulnerabilities in `web/`, denied licenses, and stale compatibility pins.
