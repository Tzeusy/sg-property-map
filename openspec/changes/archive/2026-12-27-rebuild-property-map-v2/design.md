# Design: Property map v2

## Context

The database, ingestion, canonical property identity and revisioned publication store are sound and stay. The presentation, client data path and basemap are replaced. A throwaway spike built from the live site's own published data tested the approach before this was written.

### Spike evidence

All figures are [Observed] on 2026-12-24, in Chromium at 1440x900 with an RTX 4080. Both showed the whole island with every home drawn individually, under the same scripted pan.

| Measure | Current site | Spike |
| --- | ---: | ---: |
| Frame time while panning, 95th percentile | 217 ms | 17 ms |
| Frame time while panning, worst | 450 ms | 17 ms |
| 95th percentile with a 4x slower CPU | 1,033 ms | 33 ms |
| Worst with a 4x slower CPU | 5,650 ms | 50 ms |
| JavaScript heap | 787 MB | 29 MB |
| DOM elements | 11,492 | 294 |

| Data | Current site | Spike |
| --- | ---: | ---: |
| Prices, rents and identity for all 10,695 homes | bootstrap chunks, about 1 MB each start | 292 KB |
| All transactions | one 37.6 MB file | 128 shards, 3.9 MB total, 43 KB largest |
| Building footprints matched to homes | none | 10,166 of 10,695 (95%), 1.6 MB, loaded on zoom |
| Basemap | CARTO, watermarked | 31 MB file, read in ranges |

Limits of this evidence: one desktop GPU, one run per site, a local server for the spike and the public internet for the current site. Load times are therefore not compared. No real phone was tested; phone limits stay provisional until one is.

![Spike drawing every home](evidence/spike-every-home.png)

![Spike at four zoom levels](evidence/spike.png)

## Goals / Non-Goals

**Goals:** fast enough to think with; honest about evidence; operable by an agent; cheaper to maintain than what it replaces.

**Non-Goals:** visual parity with v1; a general GIS; supporting browsers without WebGL2 beyond a usable list.

## Experience

One screen, three regions.

- **Explore panel** (left; bottom sheet on phones): search, Sale/Rent, the "colour by" choice, the histogram, then homes in view, ranked.
- **Map**: areas, then points, then buildings. Place names and stations stay legible above the data.
- **Home panel** (opens on selection): headline price with its period and sample, trend, transactions, and place signals.

A year control sits on the map. The catalog and comparison open as full views with their own addresses.

What survives from v1: Sale/Rent, personal priorities, saved places, the station network, search by keyboard, sharing, light and dark themes, and the catalog. What goes: the radar chart as the main control, the hamburger menu, the floating pill toolbar, the default red-to-green ramp, and the start guide.

## Decisions

### Decision 1: Self-hosted vector basemap

Extract Singapore from the Protomaps OpenStreetMap build into one PMTiles file, published beside the data with its fonts and attribution.

**Rationale:** No key, quota or third party can break the map again. The extract took 13 seconds. The style is ours, so the basemap can stay quiet beneath the data.

**Alternative Considered:** OneMap tiles need no key today and look local, but they are raster, cannot be restyled, and leave a third party in the critical path. OpenFreeMap has the same dependency problem. OneMap remains the documented interim fix for the current site.

### Decision 2: MapLibre GL draws the map and all homes

**Rationale:** The current lag comes from one SVG or DOM node per home. GPU layers remove that cost at the source.

**Alternative Considered:** Leaflet with a canvas renderer is smaller, but has no vector basemap, rotation or 3D buildings. deck.gl adds a second renderer without a need. The cost accepted here is about 415 KB of compressed engine code, so the panel must work before the engine arrives (Decision 4).

### Decision 3: Purpose-built, columnar data products

Publish five products: `home_index`, `home_signals`, `home_trends`, `home_transactions` (sharded by home) and `home_footprints`. Python derives them inside the export stage from the same persisted facts as today's datasets. They are derived from an export directory, so they can be rebuilt and checked without a database. An optional `home_flat_types` product carries single-type HDB figures and loads on first use.

**Rationale:** The browser needs per-home answers, not raw rows. Precomputing them removes the bootstrap index, chunk cache, filter worker and IndexedDB layers.

**Alternative Considered:** DuckDB-WASM or Parquet in the browser allows arbitrary queries but adds megabytes of engine before the first answer.

### Decision 4: Data first, map second

The Explore panel renders from the shell and `home_index` alone. The map engine loads in parallel and joins when ready.

**Rationale:** On a slow phone the engine is the largest download. A ranked, searchable list is useful without it, and it is also the fallback when WebGL is missing.

**Alternative Considered:** Block on the map. Rejected because it makes the largest asset the first impression.

### Decision 5: One state object, held in the address

A single typed state describes the view. The address encodes every shareable part. The map, panels and agent interface all read that state, and none owns a private copy. Map drawing is outside React's render cycle.

**Rationale:** Sharing, back/forward, reload and agent reproduction become one mechanism with one test surface.

**Alternative Considered:** Port the v1 bitfield. Rejected: it is unreadable and append-only. V2 reads v1 links for location, mode and priorities, and ignores the rest.

### Decision 6: Agents check meaning, not pixels

The application exposes a read-only report: current state, homes drawn, selected evidence, readiness, and counts of work done. A command-line probe drives a real browser and prints JSON plus a screenshot. Tests run against a small synthetic city committed to the repository.

**Rationale:** WebGL output is invisible to DOM queries, so agents would otherwise guess from screenshots. Work counts are stable on a busy machine, unlike timings.

**Alternative Considered:** Screenshot comparison as the main check. Rejected: GPU drivers and fonts make it flaky, which invites muting it.

### Decision 7: New `web/` directory, same stack

React, TypeScript, Vite and Vitest stay. The new application starts in `web/` with no imports from `frontend/`.

**Rationale:** A clean directory makes the deletion at cutover a directory removal instead of an untangling.

**Alternative Considered:** Rewrite inside `frontend/`. Rejected because v1 modules and 28,000 lines would leak in by import.

### Decision 8: Lands directly, publishes deliberately

Verdict: `main` is not production-sensitive, because landing on it deploys nothing; publication to `sg-property-map` is a separate command. V2 work can therefore land through one gate and one landing command, once the owner enables it. Specifications, limits, shared export code and the tools themselves stay on the review route. Hosted post-landing watching is deferred: nothing deploys from `main`, and the next landing gates the same tree again.

**Rationale:** The existing authoritative gate needs PostgreSQL and a Docker build. [Observed] The agent user has no Docker access, so agents cannot produce its evidence for a change that only touches the web application.

**Alternative Considered:** Keep one pull request and human review per slice. Under the adopted `agentic-ci` posture (Open Questions #2), `web/` and home-product slices land through the hermetic gate (`just gate`) and single landing route (`just land`), while specifications, limits, shared export code, and gate tooling retain independent exact-head review.

### Decision 9: Visual language

Neutral surfaces; one accent for interaction; saturated colour only for data. The sequential ramp runs in one direction of lightness, and is reversed for the dark theme so "more" always stands out from the ground. Change-over-time uses a two-sided ramp with a neutral middle. Station lines keep their official colours, drawn thin. Theme follows the device until the visitor chooses.

The visitor can pick another palette, reverse it, or move the ends of the scale. The default gives each colour the same number of homes across the whole island, so an expensive district is all one colour until the scale is fitted to it. The four sequential palettes (`teal`, `heat`, `violet`, `spectrum`) run one way in lightness with colour-blind-safe `teal` as the default, alongside the opt-in diverging `ryg` (`Red–Green`) palette.

**Rationale:** Making red-to-green the default implies good and bad, which price is not, and fails for red-green colour blindness; keeping `teal` as the default preserves legibility while offering `ryg` as an opt-in choice.

**Alternative Considered:** Keep the navy glass style with refinements. Rejected: it competes with the data for contrast.

### Decision 10: No third-party scripts, no offline copy

**Rationale:** Addresses can carry personal priorities, and analytics would forward them. The v1 offline copy would keep serving the watermarked map, so v2 replaces it with a worker that removes itself.

**Alternative Considered:** Keep Google Analytics with trimmed addresses, and rebuild offline support. Either can return later as its own change.

### Decision 11: 3D buildings stay in the first release

**Rationale:** An independent review suggested cutting height. It is kept because recognising a real block is central to exploring, and the spike held its frame budget. Assumed heights are marked.

Every other building is drawn too, from the background map, in one neutral colour from zoom 15. Without them a priced block stands in an empty field and its size means nothing. Homes' own buildings are left out of that layer by id, so no wall is drawn twice.

A price covers a whole private project, so one coloured tower among grey ones would mislead. A project takes all the blocks on a residential site that carries its name and holds no other home. OpenStreetMap records a podium and its towers as separate shapes; both are drawn, each at its own height.

Outlines are published as steps between corners in millionths of a degree, which halves the download.

**Alternative Considered:** Flat footprints only. This remains the fallback on slow devices.

### Decision 12: Shapes stay, colours change

Homes and areas are sent to the map once. An action changes only each home's colour, held in MapLibre feature state.

Rebuilding the shapes for every action took 277 ms with every home drawn. Changing colour state takes about 50 ms on the same machine. The map also counts as settled when its homes are drawn, without waiting for background tiles.

### Decision 13: The browser starts on prices before the application arrives

`index.html` requests the manifest and home index itself, so they download beside the script. The map engine is requested only once the index is in. On the phone profile this moved the first list from about 2.7 s to 1.5 s.

### Decision 14: Split what the source merged

The catalog behind the published data groups neighbouring HDB blocks, and a few unrelated private projects, under one record. The builder regroups transactions by the name each one carries. Split blocks are located from address points in the basemap only when the number, street and nearby blocks agree; that rule placed 97.4% of 5,421 blocks with known positions within 50 m. The collector's merge itself is not changed here.

## Evidence outside the gate

| Requirement | Evidence |
| --- | --- |
| responsiveness-001, 002, 003 | GPU timing benchmark (`web/tools/bench.mjs`, including the 4x-throttled phone profile) governs v2 cutover; real mid-tier phone measurement (`tasks.md 7.3`) is explicitly waived for v2 cutover |
| data-products-001 (previous revision), 008 | publication run and rollback rehearsal |
| explorer-014 (installed previous version) | browser test against the published site |
| explorer-015 | automated keyboard, contrast, ARIA naming, and 44px touch-target journeys (`web/journeys/`) govern v2 cutover; manual screen-reader review (`tasks.md 6.2`) is explicitly waived for v2 cutover |
| agentic-landing-004 (after release) | probe against the public address |

## Architecture

    PostgreSQL -> public export -> five home products + catalog datasets -> manifest
    Protomaps  -> basemap extract (PMTiles, fonts) ------------------------^
                                                                           |
    browser: shell -> state <-> address                                    |
                       |-> Explore panel, home panel, catalog, compare <---|
                       |-> map engine (lazy) <-----------------------------|
                       '-> agent report (read-only)

Dependencies point one way: `state` and `data` know nothing of React or MapLibre; `map` and `ui` depend on them and never on each other.

## Risks / Trade-offs

- [Risk] Low-end phones may struggle with 3D buildings. -> Mitigation: the frame budget covers a mid-tier phone profile, and buildings fall back to flat shapes before frames drop.
- [Risk] 5% of homes match no footprint, and nearby matches can be wrong. -> Mitigation: unmatched homes stay as points; the matching distance is published, and matches beyond 15 m are refused.
- [Risk] Block medians mix flat types and sizes. -> Mitigation: flat type is exported and filterable, and mixed medians say so.
- [Risk] Protomaps daily builds expire. -> Mitigation: the extract is an immutable, hashed artifact, reused until deliberately refreshed.
- [Risk] Two applications exist during the build. -> Mitigation: v1 receives only the basemap fix, and has a 30-day removal deadline after cutover.

## Migration Plan

1. Interim: switch the current site to keyless tiles, if the owner wants relief before v2.
2. Build v2 in slices behind a preview address.
3. Cut over the public URL once every mandatory scenario passes on the published artifact.
4. Roll back by republishing the previous revision, which remains available.
5. Remove v1 through the Cut Sheet within 30 days.

## Open Questions

Resolved policy positions for v2 cutover and post-cutover operations:

1. **Private web app retirement:** Post-cutover retirement removes `frontend/` in full (including the private React web UI) while retaining PostgreSQL, the FastAPI API, collectors, the scheduler, and the Telegram bot.
2. **Direct v2 landing:** Agents land `web/` and home-product slices through the hermetic gate (`just gate`) and single landing route (`just land`); specifications, limits, shared export code, and gate tooling remain subject to independent exact-head review.
3. **Scheduled monthly refresh and publication:** Scheduled monthly refreshes run `--dry-run` ingestion, home-product and site builds, verification, and summary/failure notification; public GitHub Pages publication remains human-triggered.
