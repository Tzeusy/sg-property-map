## Context

[Observed] The current doctrine defines continuous listing monitoring, requirement matching, alerts, and multi-surface delivery as core success criteria. [Observed] The current static-public, map-shell, transaction, and publication specs already provide a credible alternative center: anonymous transaction heatmaps, place overlays, property history, comparison, browser-local state, manifest contracts, and revision provenance. [Inferred] Treating that public evidence journey as the north star resolves the product conflict while retaining the durable database and operator-owned data pipeline that make the public artifacts trustworthy.

This is a large, doctrine-sensitive change. The primary public user is a Singapore buyer or renter trying to understand observed Sale prices or Rent contracts, compare properties and places, and test those choices against personal priorities before seeking transactional advice. The owner adopted the exact reviewed amendment on 2026-07-11; the complete before/after text, evidence, and blast-radius sweep are in `doctrine-amendment.md` and the canonical decision record.

## Goals / Non-Goals

**Goals:**

- Define one public product contract around Sale/Rent transaction-price research, preference/priority match, place exploration, property comparison, and explainable provenance.
- Define a hard audience boundary between the anonymous public product and any retained private/operator listing, ingestion, API, or Telegram capabilities.
- Make browser-local public state intentional without weakening PostgreSQL as the durable analytical source of truth.
- Inventory every named listing-oriented conflict and give each capability exactly one disposition.
- Preserve source-safe ingestion, revisioned static publication, parity verification, and operator-owned refresh/publish workflows.

**Non-Goals:**

- No implementation code, database migration, collector change, UI rewrite, or removal of an existing runtime surface.
- No authoritative edit occurred before explicit owner adoption; the adopted text is applied only with the same-session sweep.
- No detailed interaction design for onboarding, filters, mobile layout, comparison workspaces, or new decision-intelligence datasets; dependent changes own those contracts.
- No forecast, automated valuation, or predicted future price; those require a separately adopted evidence, uncertainty, and user-safety contract.
- No promise that retained private/operator capabilities remain forever; this change only prevents them from defining or leaking into the public product.
- No live listings, marketplace exits, portal monitoring, listing-change alerts, public accounts, or server-owned public preference state.

## Decisions

### Decision 1: Make housing-price decisions the public product center

The public product SHALL begin with a person deciding where or what to buy or rent, not with an inventory feed. Its repeated journey is: choose Sale or Rent context, explore a place or priority, inspect price evidence, compare properties, and understand the evidence and caveats.

**Rationale:** Transaction, property, and geodata evidence is durable, comparable, publishable, and already supported by the static-public architecture. It serves a broader and more stable decision need than volatile portal inventory.

**Alternative Considered:** Keep live listing matching as the center and add transaction/place tools around it. Rejected because this preserves conflicting terminology, account/state assumptions, and source fragility in the public contract.

### Decision 2: Separate public-product disposition from code existence

Capabilities are classified by promised audience and target state, not by whether code currently exists. “Retained operator/private” means the capability is explicitly outside the anonymous public contract. “Retired” means the target state no longer promises it. “Target-state replacement” means the underlying user need remains, but the listing-first contract is replaced by the new price/preference journey.

**Rationale:** A normative change can de-scope a capability without prematurely deleting operational code. This allows later cleanup to be deliberate and evidence-based.

**Alternative Considered:** Treat every existing capability as supported until code is deleted. Rejected because it makes implementation history, rather than adopted product intent, authoritative.

### Decision 3: Use Sale/Rent as public context, never listing mode

The public context SHALL be named “Sale” or “Rent” and SHALL select the relevant transaction dataset and interpretation. Public copy and contracts SHALL NOT use “buy/rent listing mode,” “inventory,” “deal,” or “listing match” when they mean transaction evidence or priority fit.

**Rationale:** Sale/Rent describes evidence and decisions without implying live marketplace inventory. It also maps directly to existing sale and rental transaction datasets.

**Alternative Considered:** Preserve `buy`/`rent` internally and expose it as-is. Rejected because public vocabulary would continue to encode the old product model even after UI surfaces changed.

### Decision 4: Keep personal public context browser-local

Anonymous priorities, weights, comparison selections, view state, and saved research SHALL remain browser-local. PostgreSQL remains authoritative for shared analytical inputs and operational records, not anonymous personal context.

**Rationale:** This supports an accountless public experience and avoids collecting personal preference state without need, while preserving one durable source for facts used across published artifacts.

**Alternative Considered:** Reuse server-owned requirements, profiles, favorites, and shortlist state. Rejected because it introduces authentication and backend availability into the static-public product and keeps listing-oriented data models as the public abstraction.

### Decision 5: Require explainable provenance at the point of decision

Every public price, priority match, and comparison SHALL make its source, time context or freshness, transformation/aggregation basis, and known limitation inspectable from the same research surface.

**Rationale:** Doctrine already requires reproducible analysis and visible degradation; a housing-price product must turn those operator-grade properties into user-visible trust.

**Alternative Considered:** Put sources and caveats only in a global methodology page. Rejected because detached documentation does not explain the evidence a visitor is currently using.

### Decision 6: Preserve static-public and operator-owned publication contracts

The anonymous product SHALL continue to consume revisioned, manifest-governed, parity-verified static artifacts. Ingestion, export, verification, promotion, rollback, and scheduling remain operator-owned workflows backed by PostgreSQL.

**Rationale:** The existing publication design supports public scale, read-only safety, reproducibility, rollback, and explicit degraded states without a live application backend.

**Alternative Considered:** Introduce a dynamic personalization API for the new preference features. Rejected because browser-local evaluation can satisfy the initial public journey while keeping operational and privacy boundaries simpler.

## Capability Disposition

Each row names one coherent capability slice and assigns exactly one disposition.

| Source | Capability slice | Disposition | Rationale / target contract |
| --- | --- | --- | --- |
| `README.md` | Portal watching, requirement matching, listing deltas, alerts, and Telegram as product identity | Target-state replacement | Replace the repository’s first-screen promise with Sale/Rent price research, preference match, place exploration, comparison, and provenance. |
| `README.md` | PostgreSQL, canonical property/transaction history, explicit pipeline stages, source safety, and operator workflows | Retained operator/private | These are the evidence and operational backbone; they are not anonymous public interactions. |
| `about/legends-and-lore/rfcs/0001-system-runtime-topology.md` | Shared database/runtime topology and equal-weight listing, matching, Telegram, and static delivery surfaces | Target-state replacement | Preserve process and dependency boundaries while naming static-public housing research as the primary public surface and scoping listing/Telegram roles privately. |
| `about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md` | Portal-safe collection, listing history, requirement matching, and public-export inputs | Target-state replacement | Preserve source-safety and normalization while separating retained private portal workflows from transaction/property/geodata evidence published publicly. |
| `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md` | Revisioned manifests, capability contracts, verification, and static-only consumption | Target-state replacement | Retain the architecture while making housing-price research its explicit anonymous public purpose. |
| `about/legends-and-lore/rfcs/0004-credential-ownership-and-job-resolution.md` | Credential ownership and deterministic shared-job resolution | Retained operator/private | Preserve as an operator/private invariant; anonymous public journeys neither expose nor depend on credentials. |
| `app-shell` | Auth-gated shell routing and full-mode application views | Retained operator/private | Authentication may remain for operator/private workflows but is not a public entry requirement. |
| `app-shell` | Listing-detail drilldown routing | Retired | The public target has property evidence and comparison, not live listing detail. |
| `app-shell` | Command palette and keyboard navigation | Target-state replacement | Preserve the fast path, but commands must open price, place, priority, provenance, and comparison workflows. |
| `api-layer` | Requirement, listing, deal, tag, listing-export, and listing-landmark endpoints | Retained operator/private | These APIs may support private workflows, but static-public research neither calls nor exposes them. |
| `agent-orchestration` | Portal collection, requirement matching, listing scoring, report generation, and notification roles | Retained operator/private | Existing orchestration may remain for private operations; the public product consumes only verified durable evidence and published artifacts. |
| `data-model` | Listing inventory, requirement matching, user tags, reports, and notification records | Retained operator/private | Persisted private/operational records may remain without defining anonymous public concepts or state. |
| `data-model` | Transaction, canonical-property, geodata, provenance, and operational records | Retained operator/private | These records remain the durable analytical backbone for public artifacts. |
| `favorites-dialog` | Listing favorites dialog, sorting, filtering, unfavorite, and delete actions | Retired | The public target replaces listing favorites with browser-local canonical-property comparison and saved research. |
| `reporting` | Requirement-scoped listing tables, deal highlights, daily summaries, and listing exports | Retained operator/private | Existing reports may remain private, but they are not public journeys or success criteria. |
| `reporting` | Grounded fact packs and statistics over durable property evidence | Target-state replacement | Reframe the user need as inspectable price, comparison, and provenance views rather than listing/deal reports. |
| `conversational-ux` | Listing search, listing detail, alerts, server-owned requirements, and profile tools | Retained operator/private | These tools may remain private but cannot surface in the anonymous public contract. |
| `conversational-ux` | Grounded decision questions over price, place, priorities, and comparisons | Target-state replacement | Preserve the research need without making chat, listings, or a live backend the required public surface. |
| `web-ui` | Listing browser, delisted view, listing detail, shortlist/ignore, and listing CSV | Retired | These surfaces make volatile listing inventory the public object of work. |
| `web-ui` | Requirement management, requirement-scoped listing scores, and server-owned profile priorities | Target-state replacement | Replace with browser-local preferences and explainable priority match over properties/places. |
| `web-ui` | Global rent/buy listing mode | Target-state replacement | Replace with Sale/Rent transaction context and price/PSF/priority-match metrics. |
| `web-ui` | Static-public shell, map, theme, geodata, transaction tabs, and dataset-aware export | Target-state replacement | Keep the interaction primitives while refocusing their composition and language on the north-star journey. |
| `web-ui` | Login, secrets, landmarks administration, and full-runtime management surfaces | Retained operator/private | These may support operators/private users but must remain absent from anonymous static-public mode. |
| `listing-actions` | Delete/hide actions and listing-tag exclusion | Retired | Per-user hiding of portal inventory has no target-state public analogue. |
| `listing-actions` | Favoriting as the need to remember and compare an option | Target-state replacement | Replace the intent with browser-local canonical-property selection, comparison, and saved research state. |
| `search-requirements` | Cross-user requirement queries, requirement-listing matching, and synchronization | Retained operator/private | Existing pipeline behavior may remain temporarily, but it is not a public product promise. |
| `search-requirements` | Priority criteria as listing rank inputs | Target-state replacement | Replace with browser-local priority inputs and explainable property/place match. |
| `search-requirements` | Frontend/API requirement lifecycle and delisted requirement views | Retired | The anonymous public experience does not manage server-owned listing requirements. |
| `housing-priority-radar` | Authenticated, server-persisted priority profile and priorities API | Target-state replacement | Replace the public contract with browser-local priorities and match explanations; any authenticated profile must be separately scoped private. |
| `housing-priority-radar` | Interactive radar visualization and immediate weight feedback | Target-state replacement | Preserve the interaction need through the browser-local priority-match contract without server save semantics. |
| `user-profile-personalization` | Server-owned priorities, landmarks, accessibility profiles, and profile workspace | Retained operator/private | Authenticated personalization may remain private but cannot be required by or leak into anonymous public research. |
| `user-landmarks` | Authenticated landmark CRUD and listing-distance context | Target-state replacement | Replace the public need with browser-local place priorities and published accessibility evidence; retain authenticated records only if separately scoped private. |
| `psf-scoring` | Requirement-scoped listing benchmarks, deal grades, and listing price-drop detection | Retained operator/private | Existing listing scoring may remain private but cannot define public metrics, labels, or alerts. |
| `psf-scoring` | Transaction-derived PSF evidence and sanity rules | Target-state replacement | Preserve the analytical need through explicitly sourced Sale/Rent PSF evidence without deal or inventory semantics. |
| `transaction-data` | Official transaction ingestion, canonical resolution, storage, filtering, spatial queries, and aggregation | Target-state replacement | Elevate these durable Sale/Rent facts to the primary public price-evidence contract. |
| `transaction-data` | Listing benchmark fallback, deal scoring, listing details, and listing-oriented reports | Retained operator/private | Keep only as private compatibility while removing it from public price interpretation and vocabulary. |
| `neighborhood-scoring` | Canonical amenity/accessibility signals currently framed as per-listing scores | Target-state replacement | Re-anchor published signals to canonical properties and places for browser-local priority match. |
| `top-right-toolbar` | Public Rent/Buy listing-mode toggle and Favorites launcher | Target-state replacement | Replace with Sale/Rent transaction context and browser-local comparison or saved-research entry points. |
| `top-right-toolbar` | Profile and ingestion launchers | Retained operator/private | Keep authenticated/operator controls outside static-public navigation. |
| `map-controls-panel` | Listing-mode controls and listing filters | Target-state replacement | Replace with Sale/Rent evidence context and research filters that do not imply live inventory. |
| `map-view-sharing` | URL and export/import fields for listing mode and listing filters | Target-state replacement | Preserve shareability while migrating the serialized public contract to Sale/Rent and research-state vocabulary. |
| `map-view-state-persistence` | Persisted listing mode, listing filters, and listing-search state | Target-state replacement | Preserve local persistence only for Sale/Rent, priorities, comparison, place, and research-view state. |
| `map-shell` | Listing markers, listing actions, and marketplace search exits | Retired | The public map must operate on canonical property and transaction evidence without live-listing or portal-exit actions. |
| `map-shell` | Transaction heatmaps, place overlays, comparison, and revision provenance | Target-state replacement | Preserve these primitives and compose them around the adopted housing-price journey. |
| `shortlist-matching` | Canonical name normalization, fingerprinting, deduplication, property catalog seeding, and shared property resolution | Retained operator/private | These data-quality capabilities support durable public evidence without becoming public shortlist semantics. |
| `shortlist-matching` | Requirement-driven listing matching and constraint filtering | Target-state replacement | Replace listing constraints with property/place preference evaluation over published evidence. |
| `proactive-alerts` | New-deal, price-drop, hot-deal, cooldown, listing-message, and daily-alert behavior | Retained operator/private | Listing-change alerts may remain only as a private workflow; they are explicitly outside the public target and cannot drive public vocabulary or state. |
| `proactive-alerts` | Generic Telegram delivery adapter and persisted delivery diagnostics | Retained operator/private | Delivery infrastructure may remain for private/operator uses only if separately scoped from listing-alert promises. |
| `telegram-bot` | Polling runtime, message chunking, bot credential ownership, and operator status/run commands | Retained operator/private | These are private operational surfaces, not part of the public product. |
| `telegram-bot` | Deals, requirements, listing queries, proactive deal alerts, and listing-centric summaries | Retained operator/private | These capabilities may remain private, but they do not belong in the target public promise or public success criteria. |
| `telegram-bot` | Grounded property comparison and statistics questions | Target-state replacement | The user need is retained in the public comparison/provenance experience; Telegram is not the required delivery surface. |
| `data-collection` | Portal listing strategies, site adapters, listing normalization, listing history, and credential-scoped portal collection | Retained operator/private | Source-safe acquisition may remain an operator capability, but live portal results never feed or appear as public listing search. |
| `data-collection` | Rate limits, retries, cooldowns, attribution, run tracking, canonical property resolution, and coordinate promotion | Retained operator/private | These load-bearing controls continue to govern any operator ingestion that supplies durable evidence. |
| `data-collection` | URA/HDB transaction ingestion and property-backed normalization | Target-state replacement | Elevate these durable Sale/Rent facts from listing benchmark support to primary public evidence. |
| `static-public-mode` | Anonymous, static-only, read-only runtime and manifest-backed datasets | Target-state replacement | Retain the runtime architecture while making the housing-price journey its explicit purpose. |
| `static-public-mode` | Listing mode, favorites, and saved-view vocabulary in browser-local state | Target-state replacement | Use Sale/Rent context, priorities, comparison selections, and research views instead. |

## Migration Plan

1. Review this draft, the independent coherence/adversarial findings, and `doctrine-amendment.md` as one owner decision packet.
2. Record explicit owner adoption, rework, or rejection. Do not infer adoption from a merge or generic approval.
3. If adopted, amend `about/heart-and-soul/vision.md` and `about/heart-and-soul/v1.md` in place and record the adoption evidence in the canonical design-decision location available at adoption time; keep target requirements `v1-reserved` and implementation blocked while the sweep is open.
4. In that same session, execute the complete governance blast-radius sweep through dedicated spec changes and documentation/design updates: retire or audience-scope listing-first requirements, define target-state replacements without compatibility clauses, update README, topology, and operator documentation, and explicitly inventory navigation and visible-copy divergence for atomic dependent implementation.
5. Verify the authoritative text and every blast-radius disposition as one owner-approved packet, then and only then promote adopted requirements to `v1-mandatory` and hand the completed changeset to `project-direction`.
6. Implement dependent product changes only after that terminal gate, with tests tagged to requirement IDs.

Rollback before adoption is deletion or rejection of this draft change; authoritative doctrine and behavior remain untouched. After adoption, rollback requires a new owner-adopted doctrine amendment and a new downstream sweep, not an unreviewed revert.

## Risks / Trade-offs

- [Risk] “Retained operator/private” becomes an excuse to preserve two products indefinitely. → Mitigation: require explicit audience scope in follow-on specs and prevent retained capabilities from appearing in public success criteria, navigation, or copy.
- [Risk] Removing live listings makes the product feel less actionable. → Mitigation: optimize for decision quality through comparisons, effective dates, place context, and provenance; marketplace referral is deliberately not the north star.
- [Risk] Browser-local preferences are lost across devices or storage clears. → Mitigation: treat that as an explicit accountless-product trade-off and consider portable local export/import only through a separately approved change.
- [Risk] Transaction datasets have release lag or uneven coverage. → Mitigation: surface period, freshness, sample size, and missing-data semantics with every affected decision view.
- [Risk] Legacy specs contradict the target state. → Mitigation: add explicit audience-boundary deltas for every affected capability and require later implementation to cite the adopted `v1-mandatory` requirements.

## Open Questions

- [Resolved] Owner option A retains listing collection and Telegram only as private/operator support; this change neither deletes nor expands those capabilities.
- [Unknown] Whether browser-local research portability is desirable after v1. It is explicitly out of scope here.
- [Unknown] Exact provenance presentation and comparison interaction details; dependent product changes must specify them before implementation.

## Feature Funnel Summary

Size: large

- G1 Motif: people need trustworthy, comparable Singapore housing-price evidence shaped by where and how they want to live, not another volatile listing feed. [Observed: current static-public and transaction capabilities; bead `pa-j7no.1`]
- G2 Doctrine: adopted — the owner selected option A on 2026-07-11; rule numbering and rules 3–7 are preserved while rules 1 and 2 are amended in place.
- G3 Topology: the public behavior lives in the static-public React/provider/export boundary; operator ingestion and PostgreSQL remain upstream, and no public write-through/API boundary is added.
- G4 Design: Decisions 1–6 and the capability disposition table define audience, vocabulary, state, provenance, and publication contracts.
- G5 Spec: `housing-price-research`, two targeted `static-public-mode` modifications, and per-capability audience-boundary deltas; all scenarios are traceable and become `v1-mandatory` only after sweep verification.
- G6 Bar: [Inferred] `th-engineering` defaults apply because `about/craft-and-care/` is absent; this change additionally requires strict OpenSpec validation, zero findings in affected trace checks, owner adoption evidence, and a completed owner-approved downstream doctrine/spec/doc changeset before implementation.

Recommended handoff: after verified sweep completion, `project-direction` sequences the already-created dependent implementation and reconciliation beads against this adopted contract.
