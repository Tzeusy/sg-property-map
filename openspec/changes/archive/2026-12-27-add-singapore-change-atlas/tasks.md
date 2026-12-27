## 1. Source Contracts and Fixtures

- [x] 1.1 Define the machine-readable Change Atlas source registry, lifecycle/date/geometry taxonomies, evidence-retention modes, field/category authority precedence, approval gates, reviewer authorization, evaluation thresholds, and per-source rate/retry/cache policies.
- [x] 1.2 Capture sanitized, retention-rights-reviewed golden fixtures for Master Plan, HDB construction, GLS, one LTA rail programme, and Paya Lebar Air Base source shapes.
- [x] 1.3 Add source-registry validation and fixtures proving rejected, stale, malformed, and unapproved sources fail closed.

## 2. Bitemporal Atlas Model

- [x] 2.1 Add explicit PostgreSQL/PostGIS migrations and ORM/Pydantic models for source releases, fetch observations, stable events, event versions, milestones, relationships, geometry versions, and planning-parcel versions.
- [x] 2.2 Add temporal, lifecycle, geometry-method, precision, confidence, and source-lineage constraints plus spatial/as-of indexes.
- [x] 2.3 Add migration downgrade and model tests for revisions, delays, cancellations, unknown timing, non-spatial events, and point/line/polygon preservation.

## 3. Deterministic Structured Ingestion

- [x] 3.1 Implement immutable content-addressed artifact storage and fetch observations with conditional requests, hashes, schema fingerprints, and duplicate suppression.
- [x] 3.2 Implement approved deterministic adapters for Master Plan/amendments, HDB construction and renewal geometry, GLS sites, and structured URA/LTA records.
- [x] 3.3 Add source-specific normalization, revision diff, idempotency, cadence, retry/cooldown, and representative historical revision tests.

## 4. Incremental Evidence-Assisted Extraction

- [ ] 4.1 Implement deterministic HTML/PDF/image normalization, reversible source mappings, structural chunk identities, and changed-block revision diffs.
- [ ] 4.2 Implement a dedicated schema-constrained extraction client with complete cache keys, durable work ownership, bounded transient retries, one recorded repair attempt, and no prose fallback.
- [ ] 4.3 Persist immutable extraction attempts, exact evidence spans, proposed claims, semantic fingerprints, validation outcomes, contradictions, token/call/cost usage, and dependency-aware invalidation.
- [ ] 4.4 Implement hard per-document, per-source-run, daily token/call/monetary budgets with visible deferral and audited overrides.
- [ ] 4.5 Add tests for zero-call unchanged refreshes, selective chunk invalidation, prompt/model/schema changes, prompt injection, hallucinated evidence, duplicate workers, crashes, removals, retries, and budget boundaries.

## 5. Review and Geometry Resolution

- [ ] 5.1 Build the proposed-claim validation and review state machine with side-by-side source diffs, evidence highlights, approval/edit/rejection, and immutable reviewer lineage.
- [x] 5.2 Implement official-geometry passthrough and reviewed coordinate, parcel-match, geocode, map-digitisation, and derived-geometry workflows with separate commitment and geometry confidence.
- [ ] 5.3 Add deterministic Singapore bounds, coordinate-system, topology, date/unit, lifecycle-transition, duplicate, contradiction, and positional-accuracy validation.
- [x] 5.4 Create and gate a human-labeled evaluation corpus measuring precision/recall, exact-evidence rate, false positives, review acceptance, cache reuse, and cost per approved claim.

## 6. Static Publication and Operations

- [x] 6.1 Define versioned static contracts for the compact event index, bounded event geometry, planning parcels, provenance, review state, capability metadata, and unsupported/degraded variants.
- [x] 6.2 Export category/time/viewport-bounded chunks or tiles with hashes and immutable revisions, preserving only accepted evidence and complete lineage.
- [x] 6.3 Extend contract governance, integrity, parity, rollback, retention, and public performance gates so a failed candidate leaves the prior active revision untouched.
- [x] 6.4 Add operator diagnostics for source freshness, diffs, cache hits, queued/deferred work, extraction attempts, tokens/cost, validation failures, contradictions, review yield, canonical lineage, and export status.

## 7. Future Context Experience

- [ ] 7.1 Add the capability-gated `Future context` research lens, preserve/restore prior heatmap state, and implement accessible horizon, category, lifecycle, and spatial-scope controls.
- [ ] 7.2 Render lifecycle and geometry uncertainty with text plus non-colour point/line/polygon treatments and explicit loading, stale, degraded, offline, and retry states.
- [ ] 7.3 Build `What may change nearby` with factual ordering, distance-basis labels, timing, capacity, source, confidence, limitations, and no price-effect language.
- [ ] 7.4 Build aligned location comparison without impact ranking or composite score, including coverage/version mismatches.
- [ ] 7.5 Integrate browser-local persistence/sharing and mobile mutually exclusive bottom-sheet behavior with 44px targets, safe areas, keyboard operation, focus management, live-region updates, and reduced motion.
- [ ] 7.6 Add unit, integration, static-provider, accessibility, responsive, performance, and browser tests covering every Future-context requirement and explicit price-inference prohibition.

## 8. Pilot, Reconciliation, and Handoff

- [ ] 8.1 Run national structured pilots for Master Plan, HDB construction, and GLS plus reviewed difficult-source pilots for one LTA rail programme and Paya Lebar Air Base.
- [ ] 8.2 Reconcile every requirement through source, snapshot, diff, extraction/parser, review, canonical event/geometry, export, and frontend evidence; create linked gap beads for any mismatch.
- [ ] 8.3 Run OpenSpec strict validation, spec-trace checks, backend/frontend quality gates, static parity verification, and representative low-end mobile performance tests.
- [ ] 8.4 Produce the Change Atlas source-risk, cost/quality, lineage, UX, failure-state, and rollback report for the parent decision-intelligence epic.
