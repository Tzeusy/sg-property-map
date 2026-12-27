## Why

This package preserves early V2 research without making it the project roadmap. The
research predates the adopted housing-price north star and contains useful source,
market, analytical, and interaction evidence alongside listing-first assumptions that
the project has since rejected for the anonymous public product.

The governing decision is
[`about/archive/decisions/2026-07-11-doctrine-housing-price-north-star.md`](../../../about/archive/decisions/2026-07-11-doctrine-housing-price-north-star.md).
The public product is anonymous Sale/Rent transaction, place, priority, provenance,
and canonical-property research. Public live-listing search, portal monitoring,
listing alerts, marketplace referrals, listing-first personalization, public accounts,
and server-owned public preference state are out of scope.

## Status and Authority

**Status: active research package; non-normative; no candidate selected.**

- The files under `research/` are historical evidence, not specifications,
  implementation plans, priorities, or approval to ship.
- The classification below supersedes roadmap language inside the research notes.
- `retain` means the research question aligns with doctrine, not that its proposed
  design is accepted or that work is authorized.
- `reframe` means only the stated doctrine-compatible version may be reconsidered.
- `reject` means the candidate must not enter the anonymous public product in its
  researched form. Useful market or failure-mode evidence may remain.
- Any candidate taken forward MUST have its own OpenSpec change with current evidence,
  concrete requirements and scenarios, architecture and source-safety analysis,
  verification scope, and recorded human owner sign-off before implementation.

This package remains active rather than archived because it is incomplete ideation:
it has no accepted design, no tasks, and no implemented behavior to sync into main
specs. It MUST NOT advance to a package-wide design or task list. Its next valid
transition is either a candidate-specific dedicated change or, after this promotion
gate is synchronized to the main spec, archival as superseded research. Archiving it
now would remove the active override for the stale main-spec backlog contract.

## What Changes

- Replace the stale listing-first V2 roadmap with a doctrine-based disposition of
  every recorded candidate.
- Mark every supporting research document as non-normative historical evidence and
  supersede its prescriptive priorities and implementation headings.
- Strengthen the sole formal delta so candidate promotion requires a dedicated,
  doctrine-compatible, signed-off OpenSpec change.
- Add no product capability, implementation task, or delivery commitment.

## Candidate Disposition

| Candidate | Disposition | Doctrine-compatible boundary |
| --- | --- | --- |
| F01 Lease decay valuation model | **Reframe** | May be researched as a transparent, caveated contextual signal over durable transaction/property evidence. It must not be presented as a valuation fact. |
| F02 ABSD / stamp duty calculator | **Reject** | Tax and legal calculation is outside public V1 and would require a separately adopted legal-data and disclaimer contract. Preserve only source notes. |
| F03 Rent-versus-buy calculator | **Reframe** | Transaction-based rental-yield statistics and historical yield trends may support price research. A broader rent-versus-buy scenario may be reconsidered only as browser-local, assumption-explicit, non-advisory analysis with no server financial profile or recommendation. |
| F04 En bloc potential scoring | **Reframe** | May become clearly labeled scenario research with provenance and uncertainty; no predictive promise. |
| F05 Neighborhood amenity and accessibility scoring | **Retain** | Directly supports place and priority research. Any new scoring behavior must extend the current geodata/accessibility specs rather than the listing-based sketch. |
| F06 GLS and upcoming supply pipeline | **Retain** | Planning and supply context can support price research when effective dates, provenance, and limitations are visible. |
| F07 Conversational property search | **Reframe** | Only grounded research Q&A and comparison over published transaction/property/geodata evidence is in scope. Live-listing search, alerts, scheduling, and hidden server memory are rejected. |
| F08 Price trend forecasting | **Reframe** | Post-V1 only, behind a separately adopted evidence, backtesting, uncertainty, and observation-versus-prediction contract. Listing-history forecasts are not the public foundation. |
| F09 Comparative market analysis reports | **Reframe** | May compare canonical properties, areas, and Sale/Rent evidence. Shortlisted live-listing narratives and marketplace actions are rejected. |
| F10 Condo facilities and quality comparison | **Retain** | Supports canonical-property comparison when facts are sourced, time-bounded, and distinguished from subjective interpretation. |
| F11 School proximity and ballot priority analyzer | **Reframe** | Proximity evidence aligns; admission/ballot interpretation requires authoritative effective-date sources and explicit limitations. |
| F12 Mortgage and affordability calculator | **Reject** | Financing advice and server-owned financial profiles are outside public V1. A future reconsideration requires a doctrine amendment, not promotion from this package. |
| F13 Portfolio tracker and net-worth impact | **Reject** | Server-owned personal portfolios and automated market valuation conflict with the anonymous browser-local public boundary. |
| F14 Proactive market intelligence alerts | **Reject** | Public listing/deal/news monitoring and alerts are outside the north star. Operator data-health notifications are a separate operational concern, not this candidate. |
| F15 Multi-property-type support | **Reframe** | Expand Singapore residential transaction research across HDB, private, EC, and landed property where reliable canonical evidence exists; do not expand public portal ingestion or commercial listing search. |
| F16 Preference learning and personalized ranking | **Reject** | Implicit behavior tracking, shortlist-driven ranking, and server-owned preference models conflict with explicit browser-local priorities. Transparent user-controlled weights remain the governing model. |
| F17 Shareable market snapshot reports | **Reframe** | Share canonical-property/area evidence and browser-local research context through a privacy-safe, static contract; do not publish listing shortlists or server profiles. |
| F18 Web push notifications | **Reject** | Deal, price-drop, and listing alerts are not a public product promise. Retained private/operator notifications do not expand public scope. |
| F19 Singapore geographic expansion | **Retain** | Broader Singapore coverage directly supports the north star when source quality, canonicalization, and publication capacity remain explicit. |
| F20 Email digest delivery | **Reject** | Public listing/deal digests are outside scope. Existing private/operator reporting may remain within its current audience boundary. |

## Other Proposal Ideas

The original proposal also named platform changes not represented as F01-F20.
They are dispositioned here so no candidate escapes the doctrine gate.

| Idea | Disposition | Rationale |
| --- | --- | --- |
| PostgreSQL migration | **Retain as completed foundation** | PostgreSQL is already the adopted analytical source of truth, not a future V2 candidate. |
| Additional listing portals | **Reject for public scope** | Portal expansion, aggregation, and marketplace coverage do not serve the anonymous research contract. No private/operator expansion is authorized here. |
| Multi-step agent reasoning | **Reframe** | Grounded orchestration may explain and compare published evidence, but it may not silently search listings, create alerts, schedule viewings, or make irreversible decisions. |
| Proactive research | **Reframe** | Operator-owned refresh and reproducible analysis are aligned; autonomous listing/news monitoring and unsolicited public recommendations are rejected. |

## Research Inventory

- `research/competitive-landscape/spec.md`: dated market observations and
  competitor patterns; its original differentiation and roadmap claims are superseded.
- `research/conversational-ux/spec.md`: reusable grounding, ambiguity, failure,
  and structured-response patterns; listing-search/action flows are rejected examples.
- `research/data-sources/spec.md`: source shapes, licensing notes, and integration
  risks that must be re-verified before reuse.
- `research/feature-ideation/spec.md`: detailed descriptions behind F01-F20;
  priorities and waves are superseded by this disposition.
- `research/neighborhood-scoring/spec.md`: an obsolete listing-centered design
  sketch containing potentially reusable scoring/source evidence.
- `research/price-forecasting/spec.md`: model and data sufficiency research that
  cannot authorize prediction behavior without a dedicated uncertainty contract.

## Capabilities

This package adds no product capability. Its sole formal delta is the candidate
promotion gate in `specs/feature-ideation/spec.md`. A future dedicated change may
cite this research, but it must trace to current doctrine and active main specs.

## Impact

- **Product behavior:** none.
- **Implementation authorization:** none.
- **Backlog priority:** none; the former rankings and implementation waves are superseded.
- **Private/operator scope:** neither deleted nor expanded.
- **Future selection:** separate doctrine-compatible OpenSpec change and recorded human owner sign-off required.
