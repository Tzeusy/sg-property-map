# Decision: Housing-Price Decisions as the Public North Star

**Status:** Adopted
**Date:** 2026-07-11
**Owner evidence:** "merge that PR if it passes our quality bar"
**Decision gate:** `pa-lme9`
**Reviewed draft head:** `d4bc6344ad4bb6c1aa2c116d8e975a2fe4088158`

## Decision

The owner selected option A from the reviewed doctrine amendment. The anonymous public product is a Singapore housing-price and preference research system centered on Sale/Rent transaction evidence, place exploration, browser-local priorities, canonical-property comparison, and explainable provenance.

Live listing search, portal monitoring, listing-change alerts, marketplace exits, listing-first vocabulary, public accounts, and server-owned public preference state are outside the public contract. Listing collection, listing analysis, authenticated APIs, reporting, and Telegram may remain only as private/operator support; this decision neither deletes nor expands them.

Deprecated server-owned housing-priority persistence and endpoints remain retired. Public priorities are browser-local and evaluated against published evidence.

## Adopted Before and After

The exact reviewed before/after language is preserved in [`doctrine-amendment.md`](../../../openspec/changes/align-housing-price-north-star/doctrine-amendment.md). The authoritative after text is applied in:

| Doctrine section | Before | Adopted after |
| --- | --- | --- |
| Thesis | Continuous market watching, listing matching, and multi-surface delivery define the product center. | Explainable transaction, property, geodata, place, priority, and comparison research defines the anonymous public product. |
| Project identity | A multi-surface property platform with listings and user state in the durable record. | A housing-price and preference research platform with public analytical evidence in PostgreSQL and anonymous personal context in the browser. |
| Non-goals | Live-listing and marketplace behavior were not excluded from public scope. | Public live listing search, portal monitoring, listing alerts, marketplace referrals, and server-owned public profiles are explicitly excluded. |
| Rule 1 | PostgreSQL stores listings, transactions, user state, and operations as one durable truth. | PostgreSQL stores shared analytical and operational truth; anonymous priorities, comparison context, and saved views are intentionally browser-local. |
| Rule 2 | Pricing and quality signals are generally explainable. | Signals identify source, period, derivation, assumptions, and limitations, and distinguish observation from interpretation or prediction. |
| V1 | Listing collection, requirement matching, change detection, and Telegram are product outputs. | Sale/Rent evidence, geodata, browser-local priorities, comparison, static publication, and operator-owned refresh are the public V1 contract. |

## Independent Review

Two independent reviewers challenged the draft for coherence, doctrine capture by an existing implementation, primary-user clarity, prediction/valuation ambiguity, private-capability scope, and conflict-inventory completeness. Their verdict was conditionally coherent and ready for owner review. Review findings and author responses remain in [`reviews/round-1.md`](../../../openspec/changes/align-housing-price-north-star/reviews/round-1.md).

## Downstream Sweep

| Area | Sweep result |
| --- | --- |
| Authoritative doctrine | `about/heart-and-soul/vision.md` and `v1.md` apply the adopted language with rule numbers preserved. |
| Structural philosophy | `about/heart-and-soul/architecture.md` records the public/private audience boundary and analytical source-of-truth model. |
| Design contracts | RFCs 0001-0003 are updated in place; RFC 0004 remains an unchanged private/operator invariant. |
| Topology | `about/lay-and-land/` records the adopted anonymous-product and private/operator boundaries while explicitly marking current UI divergence. |
| Product documentation | Root, `about/`, and static-public READMEs describe the adopted target and disclose current runtime divergence; operator guidance and setup commentary record the audience boundary. |
| Visible public copy | Left unchanged in this doctrine/spec change because the current UI requires an atomic implementation reconciliation; partial copy migration would misrepresent shipped behavior. |
| Capability spine | The active OpenSpec change defines housing research, static-public target behavior, and explicit audience-boundary requirements for every dispositioned capability. |
| Priority persistence | Stale server priority storage/API requirements are retired; the observed private profile workspace is narrowed to Secrets and Landmarks. |
| Project-shape migration | `pa-j7no.2` remains responsible for migrating the current `law-and-lore` decision/RFC home to `legends-and-lore` and adding `craft-and-care`; this sweep edits the current canonical paths in place. |
| Trace migration | `pa-j7no.3` remains responsible for backfilling IDs and scenario shape across untouched legacy main specs; every requirement changed by this decision already carries ID, Source, Scope, and valid scenarios. |
| Terminal reconciliation | `pa-j7no.6` and `pa-j7no.7` remain responsible for repository-wide implementation reconciliation and the final epic report after dependent work. |

Every capability-disposition row maps either to a same-change delta under `openspec/changes/align-housing-price-north-star/specs/` or to the explicit project-shape/trace/reconciliation beads above. Current static-public listing labels, surfaces, and marketplace exits are recorded implementation divergences, not evidence that the target is already shipped. No implementation behavior is changed by this doctrine/spec sweep.

## Verification

Final exact-head OpenSpec, affected trace, diff-sanity, no-implementation-diff, review-thread, and merge-readiness evidence is recorded in PR #306 before merge.

## Consequences

- Dependent implementation must cite the adopted `v1-mandatory` requirement IDs.
- Public UI or publication behavior that exposes live listings, marketplace exits, listing alerts, or server-owned public priorities is a spec deviation to remove, not a compatibility path to preserve.
- Private/operator listing and Telegram behavior may continue only behind explicit audience/runtime boundaries.
- Rollback requires a new owner-adopted doctrine amendment and another downstream sweep.
