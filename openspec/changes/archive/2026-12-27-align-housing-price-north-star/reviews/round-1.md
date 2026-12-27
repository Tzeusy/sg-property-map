# Housing-Price North-Star Review — Round 1

Date: 2026-07-10

Status: Completed independent draft review. Owner adoption was recorded later on 2026-07-11.

## Review Scope

Two read-only reviewers who did not author the draft inspected current doctrine, the requested listing-oriented corpus, aligned transaction/static-public capabilities, and the proposed public boundary. One reviewer focused on coherence and adversarial doctrine risk; the other produced a requirement-level conflict inventory and capability dispositions.

## Coherence and Adversarial Findings

### Finding 1: The change needs a two-level product contract

[Inferred] The repository can coherently remain a Singapore housing decision-research system while its anonymous public product becomes transaction-led Sale/Rent price research, preference/place exploration, and property comparison. Private/operator listing collection may remain only when explicitly scoped outside the public promise.

**Author response:** Accepted. `design.md` now separates the repository-level system from the primary public user and gives retained private/operator capabilities explicit dispositions.

### Finding 2: Existing static-public features do not justify doctrine by themselves

[Observed] Current doctrine intentionally defines a multi-surface platform (`about/heart-and-soul/vision.md`; `about/legends-and-lore/rfcs/0001-system-runtime-topology.md`).

[Inferred] Arguing only that the static-public implementation is already strongest would let one delivery surface bend the constitution. The defensible basis is explicit owner intent to change the primary user problem; current capabilities establish feasibility, not authority.

**Author response:** Accepted. The adoption gate requires the owner to affirm the exact buyer/renter problem and before/after doctrine text. A generic PR approval is explicitly insufficient.

### Finding 3: The primary user and falsifiable outcome were underspecified

[Inferred] The draft needed to name the public user and show what they can observably accomplish.

**Author response:** Accepted. `design.md` now names a Singapore buyer or renter, and `housing-price-research/spec.md` gives observable journeys for Sale/Rent evidence, place exploration, priority match, comparison, and provenance.

### Finding 4: Housing-price research must not imply prediction or valuation

[Observed] Existing forecasting material is not an adopted production public contract (`openspec/specs/price-forecasting/spec.md`).

[Inferred] Observed transactions, aggregates, derived interpretation, forecasts, and valuations must not be presented as interchangeable facts.

**Author response:** Accepted. The doctrine draft strengthens rule 2, the design makes forecasting a non-goal, and `REQ-housing-price-research-010` requires explicit observed/derived labels and prohibits unapproved prediction/valuation claims.

### Finding 5: Private listing-monitoring disposition still needs owner confirmation

[Unknown] The current artifacts do not prove whether the owner ultimately wants retained private listing/Telegram workflows maintained or removed.

**Author response:** Partially resolved. The disposition table conservatively marks portal ingestion, listing alerts, and Telegram listing workflows as retained private/operator where they may still have a valid non-public audience. Later cleanup may retire them through a separate approved decision, but they cannot remain public promises in the meantime.

## Conflict-Inventory Findings

[Observed] The requested corpus contains listing-first contracts across product positioning, auth/navigation, listing browser/detail/actions, server-owned requirements, requirement-listing matching, alerts, Telegram delivery, and portal-specific collection.

[Observed] The same repository already contains aligned anchors: anonymous static-only runtime, browser-local public state, Sale/Rent transaction browsing, canonical-property history, comparison, price/PSF/accessibility layers, provenance, official URA/HDB ingestion, revisioned publication, and parity verification.

**Author response:** The requirement-level inventory was consolidated into `design.md`’s capability disposition table. Every named listing-oriented main spec has one or more non-overlapping capability slices, each with exactly one disposition and rationale. `doctrine-amendment.md` separately records README, design-contract, topology, local-skill, and documentation blast radius.

## Review Verdict

[Inferred] **Conditionally coherent and ready for owner review, not adopted.** The target is implementable as a spec delta and preserves the hard database, source-safety, provenance, publication, and operator-ownership invariants. It must be rejected or reworked if the owner does not affirm the named primary user/problem and accept the explicit public de-scope of live listings, marketplace exits, portal monitoring, and listing-change alerts.

## Adoption Resolution

The owner selected option A on 2026-07-11 through the instruction **"merge that PR if it passes our quality bar"**, recorded by decision bead `pa-lme9` against exact reviewed head `d4bc6344ad4bb6c1aa2c116d8e975a2fe4088158`. This resolves Finding 5 by retaining listing collection and Telegram only as private/operator support; it does not authorize public listing behavior or a revival of removed server-owned priority persistence.
