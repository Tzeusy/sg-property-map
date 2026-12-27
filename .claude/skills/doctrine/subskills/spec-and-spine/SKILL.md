---
name: spec-and-spine
description: >
  Ground observable Property Agent behavior in OpenSpec capability specifications (openspec/)
  and active change deltas. Use before implementing features, checking spec-code drift, or
  verifying requirement traceability.
---

# Capability Specs — Spec and Spine

`openspec/specs/` holds current capability specifications; `openspec/changes/` holds active
deltas. Check active changes before treating a main spec as current, and load only the domains
touched by your task.

## Domain Lookup

| Work area | Start with |
|---|---|
| Static map (`web/`, `src/main/home_products/`, `web/tools/`) | `openspec/specs/{property-map-explorer,property-map-data-products,property-map-data-catalog,property-map-responsiveness,property-map-agent-interface,agentic-landing}/spec.md` |
| Static export & publication (`src/main/public_export/`) | `openspec/specs/{housing-price-research,static-map-publish,static-public-publication-store,static-export-contract-governance,static-public-transactions}/spec.md` |
| Transactions, geodata, & decision intelligence | `openspec/specs/{data-model,data-sources,transaction-data,geodata-operations,lta-datamall-ingestion,amenity-catalog,school-type-classification,transit-overlay,road-overlay,neighborhood-scoring,accessibility-heatmap-weight-profiles,decision-intelligence-sources,fixture-snapshots,shortlist-matching}/spec.md` |
| Local gates & `agentic-ci` (`tools/`, `justfile`) | `openspec/specs/{agentic-ci,agentic-landing}/spec.md` |
| Active change deltas | `openspec/changes/add-price-band-uncertainty-contract/` (plus `openspec/specs/price-forecasting/spec.md`) |

## Grounding & Verification

1. Identify touched domains and check active deltas in `openspec/changes/` before editing.
2. Pair observable behavior changes with their OpenSpec delta and requirement citations.
3. Validate with `openspec validate --all --strict`, `python3 scripts/spec_trace_check.py . --strict`,
   and for `web/` changes `web/requirements.json` + `web/tools/trace.mjs`.

## Related Pillars

| Need | Subskill |
|---|---|
| Constitutional doctrine | [heart-and-soul](../heart-and-soul/SKILL.md) |
| Accepted RFC design contracts | [legends-and-lore](../legends-and-lore/SKILL.md) |
| Component and runtime topology | [lay-and-land](../lay-and-land/SKILL.md) |
| Project-specific verification bar | [craft-and-care](../craft-and-care/SKILL.md) |
