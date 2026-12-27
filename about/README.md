# Property Agent Project Shape

> A Singapore housing-price and preference research system built from durable official
> transaction, canonical-property, geodata, and provenance evidence, published as a
> verified static map.

This repository is a static-map data-and-analysis system delivering anonymous Sale and Rent
transaction evidence, place quality, browser-local priorities, canonical-property comparison,
and dataset catalog inspection. Public evidence derives from a PostgreSQL (PostGIS + pgvector)
analytical system of record and ships through an explicit offline pipeline:

- official government and open-data ingestion (`src/main/collectors/`, `src/main/geodata/`)
- analytical derivation and typed read queries (`src/main/services/`, `src/main/application/`)
- revisioned static dataset export and contract governance (`src/main/public_export/`)
- database-free columnar home products and pinned map assets (`src/main/home_products/`)
- static MapLibre GL + PMTiles map application (`web/`)
- local hermetic `agentic-ci` gate, landing, watch, staging, and packaging tooling (`tools/`, `justfile`)
- explicit operator refresh, site-assembly, verification, and GitHub Pages publish scripts (`scripts/`)

## System Story

```mermaid
flowchart LR
    Sources["Official & open sources (URA, HDB, OneMap, LTA, data.gov.sg, OSM/Protomaps)"] --> Collect["Source-safe offline ingestion"]
    Collect --> DB["PostgreSQL + PostGIS + pgvector"]
    DB --> Queries["services/ & application/ queries"]
    Queries --> Export["public_export revisioned dataset store"]
    Export --> HomeProducts["home_products columnar + basemap/font build"]
    HomeProducts --> WebMap["web/ MapLibre + PMTiles static site"]
    WebMap --> Pages["GitHub Pages (Tzeusy/sg-property-map gh-pages)"]
    Pages --> Local["Browser-local priorities, saved places & comparison"]
```

Publication and build ownership is anchored in the
[geodata loader](../src/main/geodata/__main__.py),
[static dataset exporter](../src/main/public_export/__main__.py),
[home-products builder](../src/main/home_products/__main__.py),
[site assembler](../scripts/build_map_site.sh), and
[static publish workflow](../scripts/publish_static_public_to_repo.sh).

## Documentation Pillars

| Pillar | Location | Purpose |
| --- | --- | --- |
| Heart and Soul | [`about/heart-and-soul/`](heart-and-soul/README.md) | Why the project exists, what it refuses to become, and constitutional rules |
| Legends and Lore | [`about/legends-and-lore/`](legends-and-lore/README.md) | Accepted RFC design contracts for runtime topology, ingestion, publication, and boundaries |
| Spec and Spine | [`openspec/`](../openspec/) | Normative capability requirements and active change deltas |
| Lay and Land | [`about/lay-and-land/`](lay-and-land/README.md) | Component, data-flow, deployment, dependency, and integration maps |
| Craft and Care | [`about/craft-and-care/`](craft-and-care/README.md) | Project-specific execution, `agentic-ci` gating, verification, and review standards |

Agents navigate these pillars through the single `doctrine` superskill
(`.claude/skills/doctrine/SKILL.md`, mirrored to `.codex/` and `.gemini/`). Historical
decision records live in `about/archive/decisions/` and are excluded from live navigation.

## Reading Order

1. Start with [`about/heart-and-soul/vision.md`](heart-and-soul/vision.md) and [`v1.md`](heart-and-soul/v1.md).
2. Read [`about/lay-and-land/components.md`](lay-and-land/components.md) and [`data-flow.md`](lay-and-land/data-flow.md) to orient in the codebase.
3. Read [`about/legends-and-lore/README.md`](legends-and-lore/README.md) for load-bearing RFCs.
4. Consult `openspec/specs/` and active `openspec/changes/` for normative behavior.
5. Read [`about/craft-and-care/README.md`](craft-and-care/README.md) before any non-trivial change.

## Supporting Operational Sources

- [`README.md`](../README.md) and [`web/README.md`](../web/README.md)
- [`docs/SETUP_GUIDE.md`](../docs/SETUP_GUIDE.md) and [`docs/OPERATOR_RUNBOOK.md`](../docs/OPERATOR_RUNBOOK.md)
- [`docs/CI_QUALITY_GATES.md`](../docs/CI_QUALITY_GATES.md) and [`docs/data-model.md`](../docs/data-model.md)
- [`static-public/README.md`](../static-public/README.md)

## Maintenance Contract

When behavior, pipeline ownership, or release gates change, update the affected pillar,
operational guide, and `doctrine` subskill index in the same change. Operational statements
cite their implementing entry point or script directly.
