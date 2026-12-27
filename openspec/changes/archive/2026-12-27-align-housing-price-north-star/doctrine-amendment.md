# Adopted Doctrine Amendment: Housing-Price Decisions as the Public North Star

Status: **ADOPTED — downstream sweep complete**

Owner adoption: **ADOPTED — option A selected on 2026-07-11**

Evidence: Owner instruction: **"merge that PR if it passes our quality bar"**. Coordinator decision bead `pa-lme9` records this as explicit adoption of exact reviewed head `d4bc6344ad4bb6c1aa2c116d8e975a2fe4088158`, conditional on the same-session sweep and exact-head quality review.

Authority: The owner adopted this amendment. Its authoritative language is applied to `about/heart-and-soul/vision.md` and `about/heart-and-soul/v1.md` with the downstream sweep recorded in `about/archive/decisions/2026-07-11-doctrine-housing-price-north-star.md`.

## Motivation

- [Observed at reviewed pre-adoption head `d4bc6344`] `about/heart-and-soul/vision.md` centered continuous market watching, listing matching, and alerts, while `openspec/specs/static-public-mode/spec.md`, `openspec/specs/map-shell/spec.md`, and `openspec/specs/property-transaction-dialog/spec.md` already defined an anonymous transaction/geodata exploration surface.
- [Observed at reviewed pre-adoption head `d4bc6344`] The public contract already required browser-local state, static assets, transaction heatmaps, place overlays, property transaction history, and explicit revision provenance.
- [Inferred] A single transaction-price and preference-research north star will make the public product more coherent without discarding the database, ingestion, provenance, and publication systems that make its evidence trustworthy.

## Before and Adopted Vision Language

### Thesis

**Before — `about/heart-and-soul/vision.md`, “Thesis”:**

> Property search contains a large amount of repetitive research and coordination work that is valuable to users but operationally mechanical for the operator doing it. This project exists to turn that repetitive work into software: watch the market continuously, collect facts from multiple sources, normalize those facts into a durable shared model, compute comparable signals, and deliver the results through interfaces that fit the job.
>
> The repository is therefore a property research system, not just a property website. It is meant to make monitoring, filtering, benchmarking, and reporting more consistent than a human workflow built on ad hoc tabs, chat threads, and memory.

**Adopted text:**

> Singapore housing decisions are difficult because transaction prices, place quality, personal priorities, and source caveats are fragmented across datasets and interfaces. This project exists to turn durable transaction, property, and geodata evidence into an explainable research experience for people deciding where and what to buy or rent.
>
> The public product is therefore a housing-price and preference research system, not a live-listing portal or monitoring service. It helps people explore places, compare properties, understand Sale and Rent evidence, and see how their priorities affect a decision without requiring an account or handing personal state to a server.

### What This Project Is

**Before — `about/heart-and-soul/vision.md`, “What This Project Is”:**

> - a Singapore-focused multi-surface property research platform
> - a PostgreSQL-centered system of record for listings, transactions, geodata, user state, and operational metadata
> - a place where collection, normalization, analysis, and delivery are explicit stages
> - a system designed for both private user workflows and static-public publication

**Adopted text:**

> - a Singapore-focused housing-price and preference research platform
> - an anonymous public experience for Sale/Rent evidence, place exploration, priority match, and property comparison
> - a PostgreSQL-centered analytical system of record for transactions, canonical properties, geodata, provenance, and operational metadata
> - a system whose public artifacts are derived through explicit collection, normalization, analysis, verification, and publication stages
> - a repository that may retain clearly scoped private/operator capabilities without making them promises of the public product

### What This Project Is Not

**Before — `about/heart-and-soul/vision.md`, “What This Project Is Not”:**

> - an autonomous agent that closes property transactions end to end
> - a substitute for legal, financing, or negotiation judgment
> - a collection of throwaway scripts where scraping logic and product logic are mixed together
> - a frontend-first product whose core truth lives in browser state
> - a justification for putting secrets or operational state into prompts

**Adopted text:**

> - a live listing search, portal-monitoring, listing-change alert, or marketplace-referral product for the public
> - an autonomous agent that closes property transactions end to end
> - a substitute for legal, financing, or negotiation judgment
> - a collection of throwaway scripts where acquisition logic and product logic are mixed together
> - a frontend-first product whose analytical truth lives in browser state; browser-local state is reserved for anonymous preferences, comparison context, and saved views
> - a justification for putting secrets or operational state into prompts

### Durable Source-of-Truth Rule

**Before — `about/heart-and-soul/vision.md`, Non-Negotiable Rule 1:**

> PostgreSQL is the durable source of truth. Derived views, agents, and publication artifacts may come and go, but listings, transactions, user state, and operational records must trace back to persisted data.

**Adopted text — rule number remains 1:**

> PostgreSQL is the durable analytical source of truth. Derived views, agents, and publication artifacts may come and go, but transaction, canonical-property, geodata, provenance, and operational records must trace back to persisted data. Anonymous public preferences, comparison context, and saved views are intentionally browser-local and are not part of the durable analytical record.

### Reproducible Analysis Rule

**Before — `about/heart-and-soul/vision.md`, Non-Negotiable Rule 2:**

> Reproducible analysis beats hand-wavy judgment. Pricing and quality signals must be explainable in terms of datasets, transformations, and explicit rules rather than one-off intuition.

**Adopted text — rule number remains 2:**

> Reproducible analysis beats hand-wavy judgment. Pricing and quality signals must identify their source, effective period or as-of date, transformation or aggregation basis, assumptions, and known limitations. Observed transaction evidence, derived interpretation, and any separately approved forecast or valuation must be labeled distinctly rather than presented as interchangeable facts.

### Success Criteria

**Before — `about/heart-and-soul/vision.md`, “Success Criteria”:**

> - ingest and refresh property and geodata safely and repeatedly
> - preserve longitudinal history rather than only current snapshots
> - match and rank opportunities against user requirements
> - expose those results consistently through private and public surfaces
> - let operators understand why a given result or alert was produced

**Adopted text:**

> - ingest and refresh transaction, property, and geodata evidence safely and repeatedly
> - preserve effective periods, revisions, provenance, and longitudinal history instead of presenting context-free snapshots
> - let a public visitor explore Sale/Rent prices, places, priorities, and comparable properties without an account
> - explain how each displayed metric or match was derived, how fresh it is, and what limitations apply
> - publish the public experience through revisioned, parity-verified static contracts under operator-controlled refresh workflows

## Before and Adopted V1 Language

### V1 Ships

**Before — listing-oriented clauses in `about/heart-and-soul/v1.md`, “V1 Ships”:**

> - multi-source listing collection from property portals
> - user requirements and matching workflows
> - change detection for new, changed, and delisted inventory
> - Telegram notifications and report delivery

**Adopted replacement clauses:**

> - official Sale/Rent transaction ingestion, canonical-property resolution, and historical persistence
> - geodata, amenity, accessibility, and provenance publication suitable for place exploration
> - browser-local priorities and preferences that produce explainable match context without a public account
> - property and area comparison using consistent transaction-price, PSF, and contextual evidence
> - a React map-first public experience backed by revisioned static artifacts and parity verification
> - operator-owned ingestion, refresh, export, verification, and publication workflows

### V1 Explicitly Defers

**Before — `about/heart-and-soul/v1.md`, “V1 Explicitly Defers”:**

> - negotiation support or automated deal execution
> - legal, financing, or document workflow automation
> - a generalized consumer marketplace with anonymous accountless write flows
> - fully autonomous agents making irreversible user decisions
> - real-time streaming requirements that bypass the durable database model

**Adopted text:**

> - live listing search or browsing in the public experience
> - public portal monitoring, listing-change alerts, and marketplace search exits
> - server-owned accounts, profiles, favorites, or preference state for anonymous public use
> - production forecasting, automated valuation, or price prediction without a separately adopted evidence and uncertainty contract
> - negotiation support or automated deal execution
> - legal, financing, or document workflow automation
> - fully autonomous agents making irreversible user decisions
> - real-time streaming requirements that bypass the durable database model

### V1 Success Criteria

**Before — `about/heart-and-soul/v1.md`, “Success Criteria”:**

> - operators can ingest, inspect, and publish data without guessing which process owns a job
> - users can search and evaluate inventory with shared, explainable signals
> - static-public publishing remains contract-driven and verifiable
> - contributors can trace a capability from project intent to spec to code location

**Adopted text:**

> - visitors can move from a Singapore place or priority to Sale/Rent price evidence and compare properties without authentication
> - every decision signal exposes provenance, time context, and limitations in user-visible language
> - operators can ingest, inspect, verify, and publish data without guessing which process owns a job
> - static-public publishing remains revisioned, contract-driven, and parity-verifiable
> - contributors can trace each public capability from adopted doctrine through design and specification to tests and code

## Blast Radius

| Artifact | Current conflict or dependency | Required action after owner adoption |
| --- | --- | --- |
| `README.md` | First screen and architecture center portal watching, listing matching, alerts, and Telegram delivery. | Rewrite product positioning and diagrams around public price/preference research while documenting retained operator/private boundaries. |
| `about/README.md`, `about/legends-and-lore/README.md` | Project navigation and shape summaries inherit the listing-first product center. | Record the adopted target and current implementation divergence while preserving the current canonical pillar paths. |
| `docs/OPERATOR_RUNBOOK.md`, `docs/SETUP_GUIDE.md` | Operator guidance lacks an explicit public/private product boundary. | Add the audience boundary without changing retained private runtime instructions. |
| `static-public/README.md` | Describes current residential listing data as a public dataset. | Define the adopted property-evidence target and explicitly disclose the still-unreconciled current listing UI/runtime. |
| `frontend/index.html`, `frontend/vite.config.ts`, `frontend/src/components/AboutDialog.tsx`, `frontend/src/components/StartGuideDialog.tsx` | Visible copy still uses listing-first or Rent/Buy vocabulary and cannot be changed truthfully without the corresponding UI migration. | Leave unchanged in this doctrine/spec sweep; reconcile copy atomically with the dependent public-UI implementation. |
| `about/heart-and-soul/architecture.md` | Durable core names listing reconciliation and Telegram alerts as peer product surfaces. | Preserve the durable-core rules, but distinguish the public product from retained private/operator capabilities. |
| `about/legends-and-lore/rfcs/0001-system-runtime-topology.md` | Shared backbone and delivery surfaces treat listings, matching, and Telegram as product-wide. | Update the RFC in place now; preserve runtime separation and PostgreSQL. `pa-j7no.2` owns its later canonical-path migration. |
| `about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md` | Portal collection and listing history are described as accepted V1 product outputs. | Scope portal ingestion to retained private/operator use; elevate transaction/property/geodata evidence for public publication. |
| `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md` | Already supports the proposed static-public direction. | Retain; add the housing-price public purpose and browser-local preference boundary by reference. |
| `about/legends-and-lore/rfcs/0004-credential-ownership-and-job-resolution.md` | Credentials and shared-job ownership are operator/private contracts rather than public-product behavior. | Retain unchanged as an operator/private invariant; remove credential ownership from public-product positioning and UX. |
| `about/lay-and-land/` | Topology mixes public delivery with private listing/Telegram roles. | Update component and data-flow audience boundaries after adoption without changing runtime ownership facts. |
| `openspec/specs/app-shell/spec.md` | Requires authenticated views and listing-detail drilldown. | Retain authenticated shell only as private; replace the public entry contract with the anonymous map-first research shell. |
| `openspec/specs/api-layer/spec.md` | Exposes requirement, listing, deal, tag, listing-export, and listing-landmark endpoints alongside aligned transaction/property/geodata APIs. | Scope listing-first APIs to retained private/operator use; public static research must not call them. Preserve analytical APIs only as operator/export inputs. |
| `openspec/specs/agent-orchestration/spec.md` | Defines portal collection, requirement matching, listing scoring, reports, and notifications as core agent roles. | Scope listing-first orchestration privately and preserve only verified durable outputs as inputs to the public publication pipeline. |
| `openspec/specs/data-model/spec.md` | Mixes durable analytical records with listing inventory, requirements, user tags, reports, and notifications. | Preserve transaction/property/geodata/provenance records; retain listing/user workflow records only privately and keep them out of anonymous public state. |
| `openspec/specs/web-ui/spec.md` | Contains listing browser/detail, delisted views, shortlist, requirements, listing scores, profile state, and rent/buy vocabulary. | Retire public listing surfaces; replace with Sale/Rent price exploration, local priorities, comparison, and provenance vocabulary. |
| `openspec/specs/favorites-dialog/spec.md` | Requires a listing favorites dialog with filtering, unfavorite, and delete behavior. | Retire listing favorites from the public target; replace the underlying remember/compare need with browser-local canonical-property comparison and saved research. |
| `openspec/specs/reporting/spec.md` | Centers requirement-scoped listing tables, deal highlights, summaries, and listing exports while also defining grounded fact packs. | Scope listing reports privately; replace the grounded research need with inspectable price, comparison, and provenance views. |
| `openspec/specs/conversational-ux/spec.md` | Defines listing search/detail, alerts, requirements, and profiles as tools, alongside grounded research questions. | Scope listing-first tools privately and replace the research need with public price/place/priority/comparison workflows independent of chat. |
| `openspec/specs/listing-actions/spec.md` | Requires server-persisted favorite/delete actions over listings. | Retire from the public product; any retained private use must be specified separately. |
| `openspec/specs/search-requirements/spec.md` | Defines requirement-to-listing matching and sync as the main preference model. | Replace public use with browser-local preference/priority match; retain only explicitly operator-scoped pipeline behavior. |
| `openspec/specs/shortlist-matching/spec.md` | Mixes durable canonical-property resolution with listing/requirement constraints. | Retain canonical identity and normalization; replace public shortlist semantics with property comparison and preference context. |
| `openspec/specs/proactive-alerts/spec.md` | Requires listing deal, price-drop, and new-listing alerts. | Retire listing-change alerts from the target public product; separately decide whether any private notification adapter remains. |
| `openspec/specs/telegram-bot/spec.md` | Exposes listings, deals, requirements, and proactive alerts through Telegram. | Retain only explicitly private/operator commands and grounded research if still desired; remove it from public-product success criteria. |
| `openspec/specs/data-collection/spec.md` | Portal listing acquisition dominates the capability, alongside durable transaction and canonical-property paths. | Retain source-safe collectors only as private/operator inputs; public capabilities consume verified transaction/property/geodata outputs, never live portal results. |
| `openspec/specs/static-public-mode/spec.md` | Already establishes anonymous, read-only, static-only operation but still uses listing-mode and favorites vocabulary. | Apply this change’s modified requirements for Sale/Rent research and browser-local decision context. |
| `openspec/specs/housing-priority-radar/spec.md` | Requires an authenticated, server-persisted priority profile and priorities API, conflicting with anonymous browser-local public state. | Replace its public contract with browser-local priority match; retain any authenticated/private profile only under an explicit private scope. |
| `openspec/specs/user-profile-personalization/spec.md` | Requires server-owned priorities, landmarks, accessibility profiles, and a profile workspace. | Retain authenticated personalization only as private; anonymous public research remains browser-local. |
| `openspec/specs/user-landmarks/spec.md` | Defines authenticated landmark CRUD and listing-distance context. | Replace the public need with browser-local place priorities and published accessibility evidence; retain authenticated records only if separately scoped private. |
| `openspec/specs/psf-scoring/spec.md` | Mixes transaction evidence with requirement-scoped listing benchmarks, deal grades, and listing price-drop detection. | Preserve sourced Sale/Rent PSF evidence; scope listing/deal scoring privately and remove it from public vocabulary. |
| `openspec/specs/transaction-data/spec.md` | Contains the primary durable transaction pipeline but still frames benchmarks and reporting around listings and deals. | Elevate transaction ingestion, canonical resolution, filtering, and aggregation as public evidence; scope listing/deal integrations privately. |
| `openspec/specs/neighborhood-scoring/spec.md` | Defines useful canonical amenity/accessibility signals but frames their output as per-listing scores. | Re-anchor published signals to canonical properties and places for browser-local priority match. |
| `openspec/specs/top-right-toolbar/spec.md` | Public toolbar contracts still require Rent/Buy listing mode, Favorites, Profile, and Ingestion launchers. | Replace public mode/favorites actions with Sale/Rent and browser-local research entry points; scope profile/ingestion controls privately. |
| `openspec/specs/map-controls-panel/spec.md` | Public controls still expose listing-mode semantics and listing filters. | Replace them with Sale/Rent evidence context and research filters that do not imply live inventory. |
| `openspec/specs/map-view-sharing/spec.md` | Shared URLs and exports encode listing mode and listing filters. | Preserve shareability while migrating the serialized public contract to Sale/Rent and research-state vocabulary. |
| `openspec/specs/map-view-state-persistence/spec.md` | Persisted map state includes listing mode, listing filters, and listing-search state. | Preserve local persistence only for Sale/Rent, priorities, comparison, place, and research-view state. |
| `openspec/specs/map-shell/spec.md` | The map combines aligned transaction/place/provenance views with listing markers, listing actions, and marketplace exits. | Retire public listing/marketplace actions while preserving and refocusing the aligned research primitives. |
| Local project-shape skills | No local pillar-navigation skills exist; `legends-and-lore` and `craft-and-care` pillars are absent. | Complete canonical pillar/navigation work in `pa-j7no.2`; do not hide this gap inside the doctrine amendment. |

## Adoption Record

The owner considered three outcomes against the exact reviewed draft:

1. **Adopt** — record the owner, date, and evidence; then amend `vision.md` and `v1.md` in place, keep numbered rules stable, and complete the downstream sweep.
2. **Rework** — revise this draft and repeat review before any authoritative edit.
3. **Reject** — leave current doctrine authoritative and do not start dependent implementation.

Option **1. Adopt** was selected on 2026-07-11 through the owner instruction recorded above and in `pa-lme9`. The authoritative files were not edited before that decision. After the atomic downstream sweep passed strict OpenSpec validation, affected trace validation, diff sanity, and review, its target requirements were promoted together from `v1-reserved` to `v1-mandatory`.
