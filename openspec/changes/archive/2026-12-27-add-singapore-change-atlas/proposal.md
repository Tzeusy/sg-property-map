## Why

Singapore housing decisions depend on changes that are announced years before they become operational, but evidence about future rail, roads, housing supply, land use, and major infrastructure programmes is fragmented across bulk datasets, APIs, web pages, PDFs, and maps. The public research experience needs a trustworthy, time-aware way to show those facts without converting uncertain planning evidence into an opaque price forecast.

## What Changes

- Add a versioned Singapore Change Atlas for planned, committed, under-construction, delayed, cancelled, superseded, and operational changes.
- Preserve point, line, and polygon geometry together with date precision, commitment state, geometry quality, source releases, revisions, and limitations.
- Prefer deterministic bulk/API ingestion and use schema-constrained LLM extraction only for changed, unstructured official-source content.
- Make model-assisted claims reviewable, citation-backed, content-addressed, cached, and ineligible for automatic authoritative publication in the first release.
- Publish viewport- and category-bounded static artifacts for an anonymous `Future context` map lens and timeline.
- Show nearby change facts, expected date ranges, status, provenance, and uncertainty while leaving any implied price effect to the user.
- Pilot national structured coverage for Master Plan, HDB construction, and GLS data, plus difficult-source workflows for a rail programme and Paya Lebar Air Base.
- Do not introduce future price, PSF, valuation, appreciation, investment-potential, or deterministic uplift outputs.

## Capabilities

### New Capabilities

- `future-change-atlas`: Versioned source releases, change events, milestones, spatial evidence, temporal uncertainty, revisions, and deterministic publication contracts.
- `evidence-assisted-extraction`: Incremental, content-addressed extraction of facts from changed official HTML/PDF/image sources with bounded LLM use, evidence spans, review gates, caching, and reproducibility controls.
- `future-context-experience`: Map timeline, event-state rendering, selected-location evidence, comparison, mobile behavior, accessibility, and point-of-decision provenance without price inference.

### Modified Capabilities

- `data-model`: Add dedicated PostgreSQL/PostGIS Change Atlas persistence under the repository's PostgreSQL-first data-model contract.
- `static-public-mode`: Add Future context as an optional, capability-gated anonymous public research workflow with no live fallback.
- `map-shell`: Add a research lens that suspends and restores heatmap state without becoming another heatmap mode.
- `map-controls-panel`: Add capability-gated planning-horizon and evidence filters distinct from price controls.
- `map-view-state-persistence`: Persist supported Future-context state browser-locally while excluding fetched evidence.
- `map-view-sharing`: Include supported Future-context state in portable public research views.
- `static-public-capability-contract`: Add a fail-safe Future-context capability entry and artifact dependency contract.
- `static-public-bootstrap-datasets`: Add byte ceilings for the demand-loaded Atlas index and spatial chunks.
- `static-public-performance`: Add numeric Future-context interaction, memory, and storage budgets on the adopted profiles.
- `static-public-parity-gates`: Extend the controlled browser journey and diagnostics to Future context.

## Impact

- Adds PostgreSQL/PostGIS-oriented temporal and spatial models rather than forcing project areas into point-amenity records.
- Extends source policy, snapshot ingestion, normalization, review operations, static export contracts, parity verification, and operator diagnostics.
- Adds official-source adapters for URA, HDB, LTA, and related Singapore Government sources, respecting source-specific licensing and collection limits.
- Adds revisioned, chunked public artifacts and React map/timeline/insight surfaces that remain usable without a live backend.
- Introduces bounded LLM cost and review operations while preserving deterministic re-runs from accepted source snapshots and claims.
