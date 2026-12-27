# Tasks

The owner directed the rewrite to proceed on 2026-12-24 without waiting for the formal sign-off line. Each slice ends with something a visitor or agent can use, and with tests citing its requirement IDs.

## 1. Foundation: an agent can check an empty map

- [x] 1.1 Create `web/` with the state model, address encoding and one-way dependency check
- [x] 1.2 Add the five product contracts and the synthetic city
- [x] 1.3 Add the agent report, settling signal and probe command
- [x] 1.4 Add the hermetic gate; prove it catches a skipped test, a dirty tree and an empty run
- [x] 1.5 Add the landing command (it gates but does not push until the owner enables it); test it on synthetic Git repositories

## 2. Data products

- [x] 2.1 Export `home_index` with windows, samples and HDB flat type
- [x] 2.2 Export `home_trends`, `home_signals` and sharded `home_transactions`
- [x] 2.3 Add parity, unlinked-transaction and size checks to the product builder, which stops before activation
- [x] 2.4 Add the basemap extract and `home_footprints` with match quality
- [x] 2.5 Test each rule with small examples, including every absent-value case

## 3. Explore: from the island to a block

- [x] 3.1 Build the Explore panel from the index alone: search, measures, histogram, ranking
- [x] 3.2 Add the basemap, areas, points, buildings, stations and labels
- [x] 3.3 Add the home panel with trend, transactions and place signals
- [x] 3.4 Add filters, the year control and data age
- [x] 3.5 Add journeys for loading, empty, failed, no-WebGL and phone states

## 4. Decide: priorities and comparison

- [x] 4.1 Add personal match with explanations and saved places
- [x] 4.2 Add comparison
- [x] 4.3 Add carry-over of previous links and browser data

## 5. Catalog

- [x] 5.1 Rebuild the catalog on shared tables with field definitions and data dates
- [x] 5.2 Add paged transaction browsing and full CSV export
- [x] 5.3 Link rows to the map and measures to entries

## 6. Release

- [x] 6.1 Run the timing benchmark on both profiles and record raw results
- [x] 6.2 Accessibility screen-reader review — **Waived for v2 cutover**; automated keyboard navigation, contrast, ARIA naming, and 44px touch-target journeys govern cutover (`web/journeys/`), while `6.4`, `7.1`, and `7.6` remain required pre-cutover checks
- [x] 6.3 Fetch basemap and fonts with `map-assets-refresh`, and build the map in `scripts/refresh_and_publish.sh`
- [ ] 6.7 Schedule the monthly `--dry-run` refresh, verification, and failure/summary notification; public GitHub Pages publication remains human-triggered (`design.md`, Open Questions)
- [x] 6.4 Live cutover to `https://tze.how/sg-property-map/` verified at `Tzeusy/sg-property-map@988fd2f` (`rev-987e76e0ee031233`) with owner approval (source data refreshed to December 2026)
- [x] 6.5 Prepare the Cut Sheet and retire `frontend/` and legacy private/backend subsystems in full (Slice A `7d82c046` + Cut Sheet in Slice B, Decisions A1 & A2)
- [x] 6.6 At cutover, update `about/lay-and-land/`, RFC 0003, the runbook, and the publish skill

## 7. Known gaps

- [x] 7.1 Bring actions under their 100 ms limit — **Explicitly waived by owner for v2 cutover** (Decision A2, measured under host load ~24); see `web/evidence/`
- [x] 7.2 Fix the merge in the collector's catalog: HDB blocks keep their own records, and private projects take URA's published position
- [x] 7.3 Real mid-tier phone measurement — **Waived for v2 cutover**; the 4x-throttled phone benchmark (`web/tools/bench.mjs`) governs cutover, while `6.4`, `7.1`, and `7.6` remain required pre-cutover checks
- [x] 7.4 Repair amenity sources: SFA withdrew its supermarket list and NParks cut its parks list from 461 to 105, so both now come from OpenStreetMap through the basemap; a list that halves is refused
- [x] 7.5 Renew the OneMap login (2026-12-25, in the dev secrets project; reset at onemap.gov.sg/apidocs/forgetpassword); schools were placed again from it
- [x] 7.6 Colour every tower of projects whose site OpenStreetMap does not name — verified on real Dec 2026 build (`3,976` `footprints_more_blocks`, `map-site-check` PASS)
