# RFC 0003: Static-Public Publication Contract

**Status:** Accepted  
**Author:** Codex  
**Date:** 2026-04-08

## Summary

The anonymous Singapore housing-price research site (`web/`) is produced by a staged offline publication pipeline (`public_export` -> `home_products` -> `web/`). PostgreSQL exports immutable, contract-validated datasets into a revisioned store; the database-free `home_products` builder compiles those exports and pinned Protomaps/OSM basemap and font assets into columnar home products; and the static MapLibre GL + PMTiles application consumes those products under strict hash, parity, and byte-budget verification before publication to GitHub Pages.

## Motivation

The public product must remain derived from the PostgreSQL analytical record while anonymous priorities, saved places, and comparison state remain browser-local. Explicit versioned publication contracts ensure the static site stays fast, reproducible, self-hosted with zero third-party map keys or runtime API calls, and safely rollbackable when data or assets change.

## Design

### Publication model

- `uv run public-map-export` writes immutable revisioned JSON/gzip datasets from PostgreSQL into `build/static-public-map/`, validates Pydantic schemas against `static_export_contract_snapshot.json`, and atomically promotes the export manifest (`src/main/public_export/`).
- `uv run map-assets-refresh` fetches the Singapore Protomaps vector basemap extract and pinned font glyphs only when the newest supported build or pinned version changes, recording source, build, size, and SHA-256 hashes in `build/map-assets/assets.json`.
- `uv run home-products-build` compiles verified `public_export` datasets and pinned basemap/font assets offline (with zero database connection) into versioned columnar products under one immutable revision (`home_index`, `home_signals`, `home_trends`, sharded `home_transactions`, `home_footprints`, and catalog/overlay tables) with an atomic `manifest.json` while retaining the previous revision for open browser sessions and rollback.
- `scripts/build_map_site.sh` assembles `web/dist/` and `build/map-site/homes/` into `build/map-site/` without publishing, preserving the active revision on any failure.

### Verification model

- Export contract governance (`scripts/check_static_export_contract_governance.py`) verifies backend dataset schema stability before export promotion.
- `home-products-build` enforces transaction-to-figure parity (recomputing medians and sample counts from published transactions), counts unlinked transactions and location verification outcomes, refuses shrunken amenity lists, and rejects basemap/font hash mismatches.
- `web/tools/budgets.mjs` enforces compressed byte budgets (`shell <= 100 KiB`, `engine <= 450 KiB`, `startupHomes <= 400 KiB`, `firstMap <= 1.25 MiB`, single-home transactions `<= 64 KiB`).
- `uv run map-site-check` validates the assembled site (`build/map-site/`) end to end (file hashes, base-path links, figure parity, and asset integrity) before `scripts/publish_static_public_to_repo.sh --site build/map-site` pushes to the `gh-pages` branch of `Tzeusy/sg-property-map`.
- Landing code on `main` never publishes; publication is always an explicit operator command, and rollback reverts the target GitHub Pages commit or promotes the prior verified revision.

### Consumer contract

The static map application (`web/`) must:

- load its basemap, fonts, symbols, and data products exclusively from its own origin with zero credentials, zero third-party scripts, and zero backend API fallback
- resolve active data products through `manifest.json` and fail closed or degrade visibly on incompatible contract versions or missing optional resources
- keep Sale and Rent contexts separate, expose source, period or freshness, sample size, derivation basis, and limitations alongside every figure, and mark approximate/unverified locations explicitly
- keep anonymous priorities, saved places, theme, and comparison context browser-local and encode shareable views in the URL without leaking private saved places by default
- omit live listing search, portal monitoring, listing alerts, marketplace exits, and server-owned public accounts

## Doctrine Alignment and Sources

This accepted publication contract implements the non-negotiable rules in
[`vision.md`](../../heart-and-soul/vision.md#non-negotiable-rules): public
artifacts derive from durable analytical truth (rule 1), decision evidence
remains reproducible and qualified (rule 2), the product supplies evidence
rather than negotiation, legal or financing advice, or transaction execution
(rule 3), operator credentials stay outside static outputs (rule 5), one
analytical fact model powers exports, columnar home products, and the map
(rule 6), and contract evolution remains spec-driven (rule 7). The anonymous
product scope and browser-local state boundary follow
[`v1.md`](../../heart-and-soul/v1.md).

## Integration

Related specs and docs:

- `openspec/specs/property-map-data-products/spec.md`
- `openspec/specs/property-map-explorer/spec.md`
- `openspec/specs/property-map-data-catalog/spec.md`
- `openspec/specs/property-map-responsiveness/spec.md`
- `openspec/specs/agentic-landing/spec.md`
- `openspec/specs/static-map-publish/spec.md`
- `openspec/specs/static-public-publication-store/spec.md`
- `openspec/specs/static-export-contract-governance/spec.md`
- `web/README.md`
- `static-public/README.md`

## Alternatives Considered

### Static site coupled to live backend HTTP endpoints

Rejected because it reintroduces live server operations, availability risk, and credential boundaries for a read-only anonymous research product.

### Unversioned one-shot build without hash, budget, or parity verification

Rejected because silent payload bloat, broken base paths, stale assets, or figure drift would reach visitors before operators detect them.

## V1 Scope

Accepted for v1:

- revisioned `public_export` dataset store with schema-contract snapshot governance
- database-free `home_products` columnar compilation and hash-pinned Protomaps/OSM asset refresh
- self-hosted MapLibre GL + PMTiles site assembly (`scripts/build_map_site.sh`), byte-budget enforcement, and `map-site-check` pre-publish verification
- explicit operator publication to `Tzeusy/sg-property-map` (`gh-pages`) with deterministic rollback

Deferred:

- server-side personalization or authenticated public endpoints
- automated unsupervised push to GitHub Pages on `main` landing
