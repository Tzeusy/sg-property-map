## Context

The repository already persists normalized geodata snapshots, skips unchanged payloads by fingerprint, publishes effective-dated canonical geodata, and activates revisioned static artifacts only after validation. Those mechanisms work well for structured APIs and bulk datasets. Future Singapore changes also appear in official HTML pages, PDFs, annex tables, schematic maps, and press releases whose facts, dates, and geometry are neither uniform nor reliably tabular.

The Change Atlas must therefore combine deterministic acquisition with bounded model-assisted extraction without making a language model an authority. It must preserve what the source said, what the system inferred, who accepted that inference, what was public at each revision, and what changed later. The anonymous public product remains static-first and factual: it helps users inspect future context and draw their own conclusions rather than projecting price effects.

## Goals / Non-Goals

**Goals:**

- Build a versioned, spatial, time-aware fact model for Singapore planning and infrastructure changes.
- Use official structured data directly and process unstructured official evidence incrementally.
- Make unchanged source refreshes consume no LLM tokens and make dependency changes invalidate only affected stages.
- Preserve exact evidence, extraction provenance, review decisions, temporal precision, geometry quality, and source revisions.
- Publish bounded static artifacts for an accessible map timeline and selected-location facts.
- Fail closed: extraction or review failures never replace the last verified public revision.

**Non-Goals:**

- Future price, PSF, valuation, appreciation, investment-potential, or causal uplift estimates.
- General web crawling, unofficial-source aggregation, or autonomous open-ended research in the first release.
- Treating a Master Plan use, conceptual diagram, or estimated date as guaranteed delivery.
- Fabricating site boundaries, exact dates, or impact areas when a source does not provide them.
- Replacing existing transaction, amenity, transit, or publication systems.

## Decisions

### Decision 1: Use a deterministic-first source registry

Every source series has an allowlisted policy that declares owner, identifier, licence, media type, cadence, collection limits, acquisition method, retained-artifact storage mode, expected geometry, date semantics, field/category-specific authority precedence, and whether assisted extraction is permitted. Bulk/API adapters run before any model-assisted path. If accepted official sources disagree and declared precedence does not resolve the field, both observations remain visible and the canonical transition requires review rather than last-write-wins behavior.

**Rationale:** Structured official facts are cheaper, more reproducible, and usually more precise than re-extracting the same information from prose.

**Alternative Considered:** Send all sources through one LLM research agent. Rejected because it increases cost, weakens reproducibility, obscures source-specific semantics, and violates the repository's source-safety contract.

### Decision 2: Separate immutable evidence from fetch observations

Exact source bytes are stored once by SHA-256 for every accepted source. The source gate declares whether bytes are redistributable or restricted to operator evidence storage; a source whose terms do not permit evidence retention is rejected from assisted extraction. Retrieval observations record fetch time, HTTP validators, publication/effective dates, adapter version, status, and failures without duplicating identical content. Raw evidence is never overwritten.

**Rationale:** A page may be fetched repeatedly without changing. Separating the blob from observations proves freshness while making unchanged refreshes inexpensive.

**Alternative Considered:** Store only the newest normalized content. Rejected because later revisions, disputes, retractions, and historical as-of reconstruction would become unverifiable.

### Decision 3: Normalize, chunk, and diff deterministically

Each raw artifact is normalized with a recorded engine/version into structural blocks with reversible source locations. HTML uses stable sections and tables; PDFs preserve page and bounding-box references; OCR output retains image/page mapping. Block and page hashes produce revision diffs. Only added or modified blocks plus bounded neighboring context are queued. Removed evidence creates a retraction proposal and never deletes canonical state automatically.

**Rationale:** Stable structural chunks minimize token use and make every extraction traceable to a source location.

**Alternative Considered:** Re-run the entire document whenever its top-level hash changes. Rejected because page metadata or a small paragraph change could repeatedly consume the full document budget.

### Decision 4: Make extraction cache identity complete

An extraction work key hashes canonical JSON containing stable source-series identity, chunk structural identity, evidence-core content hash, bounded-context hashes, offsets, chunker version, prompt content hash, response-schema version, resolved provider/model/deployment revision, taxonomy/resolver version, decoding parameters, and locale. The containing document revision/hash remains lineage metadata but does not invalidate an unchanged chunk. Validated cached output is replayed without a provider call. Changing a dependency stales only that stage and its downstream dependents; historical attempts remain immutable.

**Rationale:** A cache hit is safe only when every output-affecting input is part of its identity.

**Alternative Considered:** Cache by URL or logical model alias. Rejected because pages and aliases drift while appearing unchanged.

### Decision 5: Treat LLM output as cited proposed claims

The extraction client accepts untrusted document content as data and emits a versioned JSON schema. Each proposed claim contains typed values, units, lifecycle state, temporal precision, candidate entity/location, qualifiers, source snapshot/chunk, and one or more exact evidence spans. Evidence spans include offsets, quote hash, page/section, and optional bounding box or table cell. Deterministic validation checks that every span exactly matches immutable normalized evidence.

**Rationale:** Schema validity alone does not prevent hallucination. Exact evidence is required to review and reproduce meaning.

**Alternative Considered:** Store an LLM summary with a source URL. Rejected because a reviewer cannot distinguish supported facts from model interpolation.

### Decision 6: Quarantine all model-assisted claims in the first release

The state machine is `proposed -> validation_failed | needs_review -> approved | rejected -> superseded`. Model confidence is not evidentiary confidence. Deterministic validators assess schema, evidence integrity, units/dates, lifecycle transitions, entity resolution, duplicates, contradictions, and source authority. An authorized reviewer accepts, edits, or rejects with a recorded identity and decision. Reviewer edits preserve the original proposal. Every model-assisted claim requires review in the first release; only approved claims may enter canonical Atlas versions or public artifacts. Any future auto-promotion policy requires a separate adopted change.

**Rationale:** Initial extractor quality and source variability are unknown. Review produces both safety and a labeled evaluation corpus.

**Alternative Considered:** Auto-publish high-confidence LLM claims. Rejected for the first release. A future change may permit narrowly scoped auto-promotion only after source-specific evaluation and explicit adoption.

### Decision 7: Use a bitemporal event and geometry model

Stable events link to source-backed versions. The model records `source_published_at`, `observed_at`, `accepted_at`, canonical transaction-valid intervals, source-world/effective intervals, and public-revision activation separately. Historical known state is queryable at each boundary rather than conflating fetch, review, and publication. Expected delivery is a range with precision such as date, month, quarter, year, decade, or unknown. Canonical lifecycle states include concept, study, announced, tender scheduled/open, awarded, under construction, operational, delayed, cancelled, and superseded while retaining raw source wording; commitment remains a separate dimension.

Geometry versions use PostGIS point, line, or polygon values with roles such as site, alignment, station, and affected area. Each records method (`official_gis`, `official_coordinate`, `matched_official_parcel`, `geocoded`, `digitised`, `derived`), precision, confidence, coordinate reference system, and reviewer decision. Planning parcels remain a separate high-volume versioned layer.

**Rationale:** One current-state row cannot answer what was published when, and a point/centroid cannot truthfully represent every project.

**Alternative Considered:** Extend the point-amenity table with generic JSON fields. Rejected because spatial indexing, revision semantics, and geometry truth would remain ambiguous.

### Decision 8: Bound retries, concurrency, and cost before invocation

Extraction work uses durable idempotent keys, unique constraints, row leases/advisory locks, and atomic attempt/claim persistence. Transient 408/429/5xx and transport failures use bounded exponential backoff with jitter and `Retry-After`; authentication, quota, schema, evidence, and domain failures fail closed. At most one separately recorded schema-repair attempt is permitted.

Per-document, per-source-run, daily token, call-count, and monetary budgets are checked before dispatch. Unknown model pricing falls back to conservative token/call limits. Budget exhaustion defers visible work rather than truncating evidence. Before scheduled extraction, the source gate also adopts claim/source-class evaluation partitions, minimum sample counts, quality and regression thresholds, reviewer authorization, and audited override rules.

**Rationale:** Determinism includes duplicate suppression and predictable failure/cost behavior.

**Alternative Considered:** Reuse a generic completion helper with prose fallback. Rejected because fallback text could impersonate structured evidence and retries could multiply cost.

### Decision 9: Publish spatially bounded immutable artifacts

Only accepted canonical event versions are exported: deterministic official facts admitted under an approved registry and precedence policy, or model-assisted claims approved by an authorized reviewer. The static publication contains a compact event index and category/time/viewport-bounded geometry chunks, with separate planning-parcel tiles or chunks. Contracts carry hashes, schema versions, source/review provenance, date and geometry precision, active revision, and capability state. Candidate revisions pass contract, integrity, parity, and the numeric Future-context budgets added to the existing controlled browser profiles before atomic activation.

**Rationale:** Nationwide planning polygons are too large for a monolithic browser payload, while static-first delivery remains a doctrine requirement.

**Alternative Considered:** Query a live spatial API on every map move. Rejected because the anonymous public product must not depend on a live backend.

### Decision 10: Make Future context a factual research lens

`Future context` is separate from price, PSF, and priority heatmaps. A discrete planning horizon filters applicable evidence while the evidence as-of date remains separately visible. Lifecycle and geometry certainty use text plus non-colour styling. Selecting a property/place opens `What may change nearby`, ordered by a documented factual rule, not projected impact. Comparisons use aligned horizons, categories, spatial scopes, and coverage fields without a composite future-potential score.

**Rationale:** Users asked for facts from which they can form their own price view. A separate lens prevents planning evidence from looking like an extension of observed prices.

**Alternative Considered:** Colour every area by predicted uplift. Rejected because no adopted forecasting contract exists and visual precision would exceed the evidence.

### Decision 11: Extend active map and static-public contracts explicitly

This change adds deltas for static-public scope/capability, map shell and controls, browser-local persistence/sharing, bootstrap artifacts, controlled performance profiles, and parity journeys. It is ordered after the adopted north-star semantics and composes with the active listing-retirement and performance changes: Future context remains optional, does not replace the first-visit PSF default, and does not weaken single-heatmap, static-only, capability, or performance rules.

**Rationale:** A standalone feature spec cannot silently broaden active allowlists or persisted/public artifact contracts.

**Alternative Considered:** Defer integration deltas until implementation. Rejected because structurally valid but mutually inconsistent active requirements would remain possible.

## Active Delta Reconciliation

Five requirement identities intentionally compose an adopted public-boundary writer with this change's optional factual Future-context extension. They are not competing product definitions. The effective requirements keep every listing-retirement, anonymous-browser, static-only, and no-private-fallback constraint from the predecessor and add only the Atlas fields and capability-gated factual workflow defined by Decision 11.

| Requirement identity | Main-spec operation and source | Boundary-setting operation and source | Final operation, source, and effective outcome |
| --- | --- | --- | --- |
| `map-view-sharing/Portable Public Research URL` | Absent under this replacement title. | `retire-listing-first-product-contracts` ADDED; Source: `REQ-housing-price-research-002`. | `add-singapore-change-atlas` MODIFIED; Source: `REQ-housing-price-research-002; openspec/changes/add-singapore-change-atlas/design.md Decision 11`. The effective contract adds only supported Future-context lens, horizon, filters, and spatial scope while continuing to exclude listings, fetched evidence, review data, profiles, and private identifiers. |
| `map-view-sharing/Public Research State Export and Import` | Absent under this replacement title. | `retire-listing-first-product-contracts` ADDED; Source: `REQ-housing-price-research-007`. | `add-singapore-change-atlas` MODIFIED; Source: `REQ-housing-price-research-007; openspec/changes/add-singapore-change-atlas/design.md Decision 11`. The effective contract adds only supported Future-context fields while fetched evidence, review data, and private state remain prohibited. |
| `map-view-state-persistence/Persist Browser-Local Research State` | Absent under this replacement title; the listing-oriented main persistence requirement is retired separately. | `retire-listing-first-product-contracts` ADDED; Source: `REQ-housing-price-research-007; openspec/changes/add-expressway-road-overlays/specs/map-view-state-persistence/spec.md#Persist map control state to localStorage`. | `add-singapore-change-atlas` MODIFIED; Source: `REQ-housing-price-research-007; openspec/changes/add-expressway-road-overlays/specs/map-view-state-persistence/spec.md#Persist map control state to localStorage; openspec/changes/add-singapore-change-atlas/design.md Decision 11`. The effective contract adds only supported Future-context fields while listing state, fetched evidence, review data, profiles, and private identifiers remain prohibited. |
| `static-public-mode/Static-public mode is read-only and scope-limited` | Main `Requirements`; Source: `[Observed] f1b975a:openspec/specs/static-public-mode/spec.md#Static-public mode is read-only and scope-limited`. | `align-housing-price-north-star` MODIFIED; Source: `doctrine-amendment.md #Before and Adopted Vision Language`. | `add-singapore-change-atlas` MODIFIED; Source: `openspec/changes/align-housing-price-north-star/doctrine-amendment.md #Before and Adopted Vision Language; openspec/changes/add-singapore-change-atlas/design.md Decision 11`. The effective contract adds an optional capability-supported factual Future-context workflow; listing-first and backend-dependent surfaces remain excluded. |
| `static-public-mode/Browser-local saved state` | Main `Requirements`; Source: `[Observed] f1b975a:openspec/specs/static-public-mode/spec.md#Browser-local saved state`. | `align-housing-price-north-star` MODIFIED; Source: `design.md #Decision 4: Keep personal public context browser-local`. | `add-singapore-change-atlas` MODIFIED; Source: `openspec/changes/align-housing-price-north-star/design.md Decision 4; openspec/changes/add-singapore-change-atlas/design.md Decision 11`. The effective contract adds supported Future-context lens, horizon, and filters while retaining browser-only persistence and no server fallback. |

`openspec/delta-writer-order.json` records `add-singapore-change-atlas` as the final writer after the named predecessor for exactly these five identities. This ordering metadata does not approve or enable Atlas UI behavior: the Migration Plan still requires compatible verified artifacts, publication and parity gates, and capability support before the Future context lens may appear.

## Risks / Trade-offs

- **[Risk] Official pages change structure and invalidate selectors.** -> Preserve raw snapshots, fail closed, surface schema drift, and require source-adapter review.
- **[Risk] OCR or chunk changes cause unnecessary extraction.** -> Version normalization/chunking and test stable page/block hashing on golden fixtures.
- **[Risk] A model returns plausible unsupported facts.** -> Require exact evidence spans, domain validation, quarantine, and human review.
- **[Risk] Human review becomes the throughput bottleneck.** -> Prioritize changed/high-value claims, show side-by-side diffs, deduplicate semantic claims, and measure acceptance/cost per approved claim before considering narrower automation.
- **[Risk] Conceptual geometry looks authoritative.** -> Store geometry method separately from commitment, use distinct rendering, and never fill inferred buffers as official areas.
- **[Risk] Source removal is mistaken for cancellation.** -> Create a retraction proposal; require a source-backed lifecycle change or review decision.
- **[Risk] Static artifacts become too large.** -> Chunk by category/time/viewport, simplify only with recorded tolerances, and extend public performance budgets.
- **[Risk] Model/provider drift breaks reproducibility.** -> Store exact request/output/version metadata and replay accepted claims from the database rather than re-calling the provider.
- **[Risk] Planning facts are interpreted as price advice.** -> Prohibit price inference in contracts, copy, ordering, colour, and tests.

## Migration Plan

1. Approve the source registry, storage/redistribution rights, authority precedence, evaluation thresholds, reviewer authorization, and representative immutable fixtures without public UI changes.
2. Add event, version, milestone, geometry, extraction, evidence, and review models with explicit migrations and rollback.
3. Ingest deterministic Master Plan, HDB construction, and GLS feeds into a non-public Atlas revision.
4. Pilot assisted extraction and reviewed geometry on one rail programme and Paya Lebar Air Base; build the labeled evaluation corpus.
5. Add static contracts and performance/parity gates; publish capability metadata as unsupported until verified artifacts exist.
6. Enable the Future context lens only after end-to-end provenance, accessibility, mobile, degraded-state, and publication tests pass.
7. Roll back by activating the previous static revision and disabling the capability; retain immutable evidence and review history.

## Open Questions

- Should the first operator review surface be an internal React route or a CLI-generated review packet?
- At what volume does vector-tile publication become preferable to revisioned GeoJSON chunks for Master Plan parcels?
- After the first-release labeled corpus exists, is there any source/claim class worth proposing for separately adopted auto-promotion?
