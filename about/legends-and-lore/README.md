# Legends and Lore

**Trigger:** Offline ingestion, static dataset export, columnar home-product derivation, and local quality gates drifted on stage ownership and contract boundaries until accepted RFCs anchored the shared seams.

This pillar holds the accepted RFC design contracts that govern cross-subsystem structure in
Property Agent. Capability-level requirements live in `openspec/`; operational procedures live
in `docs/`. Historical decision records live under `about/archive/decisions/` and are excluded
from active routing.

## Reading Order

1. Pick the RFC matching the subsystem you are touching from the index below.
2. Pair it with the governing OpenSpec capability specs in `openspec/specs/` and active `openspec/changes/`.
3. Check [`about/lay-and-land/`](../lay-and-land/README.md) for concrete file placement and [`about/craft-and-care/`](../craft-and-care/README.md) for required verification gates.

## Accepted RFC Index

| RFC | Status | Topic |
| --- | --- | --- |
| [`rfcs/0001-system-runtime-topology.md`](rfcs/0001-system-runtime-topology.md) | Accepted | Offline static-map runtime topology, PostgreSQL analytical backbone, and local `agentic-ci` gates |
| [`rfcs/0002-data-collection-and-normalization.md`](rfcs/0002-data-collection-and-normalization.md) | Accepted | Source-safe official and open-data ingestion, normalization, geodata, and durable persistence |
| [`rfcs/0003-static-public-publication-contract.md`](rfcs/0003-static-public-publication-contract.md) | Accepted | Revisioned `public_export` -> `home_products` -> `web/` MapLibre/PMTiles publication and verification contract |
| [`rfcs/0005-modular-boundaries-and-change-safety.md`](rfcs/0005-modular-boundaries-and-change-safety.md) | Accepted | `application/`, `public_export/`, `home_products/`, and `web/` dependency boundaries and risk-scaled safety gates |

## Load-Bearing Contracts

| Contract | Why It Matters | Primary Sources |
| --- | --- | --- |
| PostgreSQL as analytical system of record | Keeps official transaction, property, and geodata facts durable while anonymous public preferences stay browser-local | [`vision.md`](../heart-and-soul/vision.md), `openspec/specs/data-model/spec.md` |
| Staged offline pipeline topology | Keeps ingestion, dataset export, columnar product compilation, and GitHub Pages publication explicit with no long-running API or scheduler | [`RFC 0001`](rfcs/0001-system-runtime-topology.md), [`docs/OPERATOR_RUNBOOK.md`](../../docs/OPERATOR_RUNBOOK.md), `openspec/specs/static-map-publish/spec.md` |
| Source-safe official & open-data collection | Treats rate limits, bounded retries, cooldowns, and caching as part of correctness | [`RFC 0002`](rfcs/0002-data-collection-and-normalization.md), [`AGENTS.md`](../../AGENTS.md), `openspec/specs/data-sources/spec.md` |
| Revisioned static-map publication (`public_export` -> `home_products` -> `web/`) | Keeps columnar products, pinned basemap/font assets, budgets, and parity verifiable with zero runtime backend dependency | [`RFC 0003`](rfcs/0003-static-public-publication-contract.md), [`web/README.md`](../../web/README.md), `openspec/specs/property-map-data-products/spec.md`, `openspec/specs/static-public-publication-store/spec.md` |
| Modular boundaries & `agentic-ci` change safety | Enforces one-way layer dependencies, hermetic gating, and review trailers across Python and `web/` | [`RFC 0005`](rfcs/0005-modular-boundaries-and-change-safety.md), [`docs/CI_QUALITY_GATES.md`](../../docs/CI_QUALITY_GATES.md), `openspec/specs/agentic-ci/spec.md`, `openspec/specs/agentic-landing/spec.md` |
