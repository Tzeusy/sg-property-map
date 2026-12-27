# Project Engineering Additions

The canonical `/th-engineering` engineering bar applies by reference. This file records only
Property Agent's project-specific invariants.

## Production-Sensitivity Verdict (`main` Is Not Production-Sensitive)

`main` is **not production-sensitive**. Landing a commit on `main` deploys nothing:

- Public site release to the `gh-pages` branch of `Tzeusy/sg-property-map` (GitHub Pages) is a
  separate, explicit operator publication command
  ([`scripts/refresh_and_publish.sh`](../../scripts/refresh_and_publish.sh) /
  [`scripts/publish_static_public_to_repo.sh`](../../scripts/publish_static_public_to_repo.sh)).
- Local PostgreSQL storage ([`docker-compose.yml`](../../docker-compose.yml)) is started
  explicitly for offline data refresh and export.

This verdict authorizes local hermetic gating (`just gate` / `tools/gate`) and local landing
(`just land` / `tools/land`) paired with an independent cold post-landing watcher
(`tools/watch-main`) as the repository's delivery posture.

## Source Safety Is Correctness

Any collector, geodata ingestion, retry, or caching change must preserve the mandatory
source-safety policy in [`AGENTS.md`](../../AGENTS.md) and
[`RFC 0002`](../legends-and-lore/rfcs/0002-data-collection-and-normalization.md). Changes must
document request-rate, concurrency, retry, cooldown, and cache impact. Code that can overrun
an official or open data source is defective regardless of functional output.

## Analytical Claims Stay Traceable

Price, PSF, yield, trend, accessibility, comparison, and derived signals must preserve source,
effective period or as-of context, sample size, transformation basis, assumptions, and
limitations per [`vision.md`](../heart-and-soul/vision.md). Observed evidence and derived
interpretation stay distinctly labeled.

## Static Publication Is a Release Contract

Changes affecting `src/main/public_export/`, `src/main/home_products/`, or `web/` must preserve
the revisioned, hash-verified, budget-checked, parity-checked release contract in
[`RFC 0003`](../legends-and-lore/rfcs/0003-static-public-publication-contract.md) and
`openspec/specs/property-map-data-products/spec.md`. Backend unit tests alone do not verify a
shipped static map consumer.

## Secrets Never Enter Agent Context

Secret-handling rules in [`AGENTS.md`](../../AGENTS.md) are a hard boundary. Operator
processes may read named environment variables internally, but code, logs, fixtures, prompts,
issue text, static artifacts, and verification output must never expose secret values.
