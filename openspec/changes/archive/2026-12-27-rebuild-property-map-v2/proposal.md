# Proposal: Rebuild the public property map (v2)

Status: round 2. Baseline: `e15d77a0`. On 2026-12-24 the owner directed work to continue through the rewrite without pausing, so implementation proceeds on `feat/map-rebuild`. The formal sign-off line is left for the owner. Merging, publishing, enabling direct landing and deleting v1 each wait for that approval.

## Why

The public map answers the right question (what does housing cost here, and why?) through an interface and data path that no longer hold up.

- [Observed] Every basemap tile carries an "API KEY REQUIRED" watermark, because CARTO now requires a key. The site cannot hide a key: it is static.
- [Observed] With all housing blocks shown, the page holds 11,492 DOM elements. While panning, the 95th-percentile frame takes 217 ms on a fast desktop and 1,033 ms with a 4x slower CPU.
- [Observed] Some evidence is wrong. Spring Grove, near Orchard, is plotted in Yishun. For 7,034 of 7,103 HDB blocks the stated remaining lease is more than a year too long, by a median of 5.9 years.
- [Observed] A default visit transfers 15.0 MB in 15 seconds. Browsing transactions requires one 37.6 MB file.
- [Observed] The live data is dated 2026-07-21, and all 12 geodata families report `degraded`. The page does not say so prominently.
- [Observed] HDB flat type is stored in PostgreSQL (`transactions.hdb_flat_type`) but is not exported, so a visitor cannot separate 3-room from 5-room prices.

The motif: a person moves from "all of Singapore" to "this block" by asking successive questions, and each answer must arrive before they lose the thread.

## What Changes

- **BREAKING** A new public application replaces the current static-public frontend.
- A self-hosted vector basemap replaces CARTO. It needs no key and no third-party tile service.
- Homes are drawn by the GPU: areas when zoomed out, points in between, and real building footprints up close.
- One control, a histogram of homes in view, acts as legend, filter and summary.
- Compact, purpose-built data products replace the 11 heatmap datasets for this application.
- The data catalog keeps its groups, tables, source links and CSV export, and gains freshness, field definitions and links to the map.
- The application exposes a read-only interface that lets an agent drive and check it without reading pixels.
- **BREAKING** Offline use, JSON state export and Google Analytics are dropped from the public map.
- One hermetic gate and one landing command cover the new application.

## Success Criteria

1. No visitor sees a key warning, and no tile request leaves the site's own origin.
2. The scenario in the owner's screenshot (every block shown, panning) holds the frame budget in `property-map-responsiveness`.
3. A visitor can go from the island view to a named block's sale history in three actions or fewer.
4. Every displayed price states its period and sample size.
5. An agent can verify, offline and from one command, every mandatory scenario except those that need hardware timing, the public site or a person. Those are listed with their evidence in `design.md`.

## Capabilities

### New Capabilities

- `property-map-explorer`: exploring, filtering, ranking, inspecting, comparing and sharing homes.
- `property-map-responsiveness`: latency, transfer and work budgets.
- `property-map-data-products`: the published data contracts, evidence rules, basemap and freshness.
- `property-map-data-catalog`: the retained and extended catalog.
- `property-map-agent-interface`: deterministic, machine-readable operation of the application.
- `agentic-landing`: the gate and landing route for the new application.

### Modified Capabilities

None before cutover. Existing capabilities govern the current application until it is retired (see Cost and Offset). Of the active changes, `align-housing-price-north-star` is kept and implemented here. From `retire-listing-first-product-contracts`, Sale/Rent vocabulary and browser-local state are kept, while JSON import/export and offline use are retired for the public map. Change Atlas data is kept and its interface deferred.

## Impact

- New `web/` application; new package `src/main/home_products/`; new gate and landing scripts in `web/tools/`; one added field, `hdb_flat_type`, in the browsable transaction export.
- Public URL and hosting are unchanged. GitHub Pages serves the basemap file through HTTP range requests.
- No database schema change. No change to collectors, their request rates, retries or caches.
- The publisher makes one new download, the Protomaps basemap extract, at most once per publication.

## Cost and Offset

The repository's shape scan reports `OVERGROWN` with nine stale changes, so this proposal names what it deletes. Deletion takes one owner-signed Cut Sheet, due within 30 days of v2 going live:

- The static-public frontend: `MapShell`, `MapShellDiscovery`, `MapControlsPanel`, `TopRightToolbar`, `AccessibilityRadarCard`, the static providers, Leaflet, and their tests.
- The heatmap, filterable-heatmap and heatmap-bootstrap datasets, once no retained consumer reads them.
- The main specs `map-shell`, `map-controls-panel`, `top-right-toolbar`, `map-view-sharing`, `map-view-state-persistence`, `housing-priority-radar`, `static-public-bootstrap-datasets`, `heatmap-client-aggregation` and `static-public-heatmap-filter-engine`.
- Five unsigned changes this one supersedes: `define-public-map-performance-budgets`, `first-glance-discoverability`, `guided-first-task-map-affordances`, `add-expressway-road-overlays` and `v2-feature-enhancements`.

## Out of Scope

- Live listings, marketplace links, alerts, accounts, and server-side visitor state (excluded by `about/heart-and-soul/v1.md`).
- Price forecasting or automated valuation.
- Redesign of the Telegram bot, private API, or portal collectors.
- Routing-based travel time. Distances are straight-line and labelled so.
- Change Atlas presentation; its published datasets remain untouched.
