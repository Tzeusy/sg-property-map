# Vision

Maturity tier: personal-homelab

## Thesis

Singapore housing decisions are difficult because transaction prices, place quality, personal priorities, and source caveats are fragmented across datasets and interfaces. This project exists to turn durable official transaction, canonical-property, and geodata evidence into an explainable static-map research experience for people deciding where and what to buy or rent.

The product is an anonymous housing-price and preference research map, not a live-listing portal or monitoring service. It helps visitors explore places, compare properties, inspect Sale and Rent transaction evidence, and see how their priorities affect a decision without requiring an account, live backend server, or server-side personal state.

## What This Project Is

This project is:

- a Singapore-focused housing-price and preference research platform
- an anonymous static-map experience (`web/`, MapLibre GL + PMTiles) for Sale/Rent evidence, place exploration, priority match, property comparison, and dataset catalog inspection
- a PostgreSQL-centered analytical system of record for official URA and HDB transactions, canonical properties, OneMap/LTA/data.gov.sg/OSM geodata, provenance, and operational metadata
- a staged offline pipeline (`public_export` -> `home_products` -> `web/`) whose published GitHub Pages artifacts are built, contract-checked, and parity-verified before promotion

## What This Project Is Not

This project is not:

- a live listing search, portal-monitoring, listing-change alert, or marketplace-referral product
- an autonomous agent that closes property transactions end to end
- a substitute for legal, financing, or negotiation judgment
- a long-running web API, user-account platform, chat bot, or Kubernetes service cluster
- a collection of throwaway scripts where acquisition logic and product logic are mixed together
- a frontend-first product whose analytical truth lives in browser state; browser-local state is reserved for anonymous preferences, saved places, comparison context, and shareable view state
- a justification for putting secrets or operational state into prompts

## Non-Negotiable Rules

1. PostgreSQL is the durable analytical source of truth.
   Derived views, columnar products, and static bundles may come and go, but transaction, canonical-property, geodata, provenance, and operational records must trace back to persisted data. Anonymous public preferences, saved places, comparison context, and saved views are intentionally browser-local and are not part of the durable analytical record.

2. Reproducible analysis beats hand-wavy judgment.
   Pricing and quality signals must identify their source, effective period or as-of date, transformation or aggregation basis, assumptions, and known limitations. Observed transaction evidence, derived interpretation, and any separately approved forecast or valuation must be labeled distinctly rather than presented as interchangeable facts.

3. Human responsibility stays with the human.
   The system automates data refresh, verification, and analysis, not negotiation, legal advice, financing advice, or final transaction execution.

4. Source safety is part of correctness.
   Rate limits, bounded retries, cooldowns, caching, and respectful collection behavior against official and open data sources are not optimization details; they are part of the contract of a working system.

5. Credentials always have an owner.
   Operator and pipeline secrets stay outside prompts, logs, fixtures, static artifacts, and source control, with explicit environment or secret-manager ownership; published static sites and browser sessions carry zero credentials.

6. One core fact model powers every derived layer.
   One PostgreSQL analytical fact model powers static export datasets (`public_export`), offline columnar home products (`home_products`), and the static map (`web/`) without forking domain logic.

7. Spec-driven change is preferred over ad hoc evolution.
   OpenSpec is the place where capabilities become explicit and reviewable before or alongside implementation.

## Success Criteria

The project is successful when it can:

- ingest and refresh official transaction, canonical-property, and geodata evidence safely and repeatedly
- preserve effective periods, revisions, provenance, and longitudinal history instead of presenting context-free snapshots
- let an anonymous visitor explore Sale/Rent prices, places, priorities, comparable properties, and the dataset catalog without an account or live backend
- explain how each displayed metric or match was derived, how fresh it is, and what limitations apply
- publish the public map through revisioned, hash-verified, parity-checked static contracts under operator-controlled refresh workflows

## Practical Implications

These rules imply a system that prefers explicit boundaries over clever coupling:

- official and open-data collectors are bounded by source policy and do not own product truth
- offline builders derive columnar products and map assets from verified exports rather than opening ad hoc database connections from client code
- public research combines durable published evidence with intentionally browser-local personal context
- static publication to GitHub Pages is a derived, hash-verified artifact with explicit contracts, size budgets, and parity checks
