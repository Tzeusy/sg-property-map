---
name: doctrine
description: >
  Load Property Agent's own normative knowledge before deciding, implementing, or reviewing:
  doctrine (why the project exists, what it refuses to build), design contracts (accepted RFCs
  for runtime topology, collection, publication, and boundaries), capability specs (openspec
  requirements and active changes), topology (where web/, src/main/, tools/, and docker/postgres
  live), and engineering standards (source safety, static release gates, and agentic-ci
  discipline). Routes to one pillar; do not guess project conventions from code alone.
  Triggers: "what does this project believe", "is this in scope", "check the spec", "which RFC
  covers this", "where does this live", "what's the engineering bar here", "how should this be
  tested or reviewed".
---

# Property Agent Doctrine Router

Project knowledge is organized into five pillars. Load **at most one** pillar navigator under
`subskills/` for an ordinary task, then read only the files that navigator points at.

## Discover subskills

```bash
PKG="$(dirname "$canonical_skill_file")"
find "$PKG/subskills" -maxdepth 2 -name SKILL.md
for f in "$PKG"/subskills/*/SKILL.md; do
  printf '=== %s ===\n' "$f"
  sed -n '1p;2,/^---$/p' "$f"
done
```

## Routing table

| The question is... | Pillar | Load |
|---|---|---|
| WHY — housing-price north star, non-goals, v1 scope, constitutional rules | Doctrine | [heart-and-soul](subskills/heart-and-soul/SKILL.md) |
| HOW — accepted RFCs for offline topology, official ingestion, static publication, and module boundaries | Design contracts | [legends-and-lore](subskills/legends-and-lore/SKILL.md) |
| WHAT — normative OpenSpec requirements, active deltas, and traceability | Capability specs | [spec-and-spine](subskills/spec-and-spine/SKILL.md) |
| WHERE — component inventory (`web/`, `src/main/home_products/`, `src/main/`, `tools/`, `docker/postgres`), data flows, and publication | Topology | [lay-and-land](subskills/lay-and-land/SKILL.md) |
| WHO WE ARE WHEN WE BUILD — source safety, static release contracts, secret boundaries, and `agentic-ci` gate/landing standards | Engineering standards | [craft-and-care](subskills/craft-and-care/SKILL.md) |

## Routing rules

- Load one pillar per question. Crossing pillars means sequential targeted loads, not a bulk read.
- Deciding what to build, prioritizing, or auditing project shape belongs to `/th-projects`.
  Generic change-level engineering judgment belongs to `/th-engineering`. This router covers
  Property Agent's own recorded knowledge.
- If no pillar covers the question, answer from the router or report that the project has not
  recorded it. Do not browse subskills speculatively.
