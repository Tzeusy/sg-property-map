---
name: legends-and-lore
description: >
  Load Property Agent's accepted RFC design contracts before changing offline runtime topology,
  official data ingestion and normalization, static-map publication, or cross-subsystem
  modular seams.
---

# Design Contracts — Legends and Lore

`about/legends-and-lore/` holds accepted RFCs that anchor cross-subsystem contracts. Read only
the RFC governing the subsystem you are modifying; capability behavior remains in OpenSpec.

## RFC Index

| RFC | File | Read when... | Key content |
|---|---|---|---|
| Overview | `about/legends-and-lore/README.md` | Orienting to load-bearing contracts | Contract map and authoritative detail sources |
| 0001 | `about/legends-and-lore/rfcs/0001-system-runtime-topology.md` | Changing offline pipeline roles, PostgreSQL ownership, or GitHub Pages release boundaries | Static-map topology with PostgreSQL analytical core and local `agentic-ci` |
| 0002 | `about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md` | Changing official/open collectors, source policy, provenance, or canonicalization | Source-safe URA, HDB, OneMap, LTA, data.gov.sg, and Protomaps/OSM ingestion |
| 0003 | `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md` | Changing `src/main/public_export/`, `src/main/home_products/`, or `web/` | Revisioned `public_export` -> `home_products` -> `web/` MapLibre/PMTiles contract |
| 0005 | `about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md` | Refactoring `application/`, `public_export/`, `home_products/`, `web/`, or safety gates | One-way dependency arrows, stable seams, serialization, and risk-scaled gates |

## Related Pillars

| Need | Subskill |
|---|---|
| Constitutional purpose and non-goals | [heart-and-soul](../heart-and-soul/SKILL.md) |
| Normative capability requirements | [spec-and-spine](../spec-and-spine/SKILL.md) |
| Component and runtime placement | [lay-and-land](../lay-and-land/SKILL.md) |
| Project-specific execution quality | [craft-and-care](../craft-and-care/SKILL.md) |
