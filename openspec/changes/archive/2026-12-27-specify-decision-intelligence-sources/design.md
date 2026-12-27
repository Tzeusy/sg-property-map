## Context

The adopted product is anonymous, static-first Singapore housing-price research. It already has durable transaction/geodata provenance and an active Change Atlas contract, but the next decision-intelligence features depend on heterogeneous source classes: open tabular indices, official HTML/XLSX policy tables, existing authenticated transport snapshots, browser-local assumptions, and versioned internal Atlas outputs. The older V2 research is explicitly non-normative and rejects its prior advisory calculator framing.

Stakeholders are public researchers, operators who refresh and publish evidence, reviewers responsible for source and product semantics, and implementers of the dependent market, cost, supply, and commute features. The source registry and fixtures in this change are policy/evidence artifacts only.

## Goals / Non-Goals

**Goals:**

- admit or reject every candidate with reproducible identity, rights, shape, cadence, revision, access, fallback, and collection policy;
- define exact user questions, temporal/geographic keys, formulas, assumptions, caveats, confidence, and missing-data behavior;
- reuse existing Change Atlas and transport ingestion foundations;
- fail closed on unsigned policy versions, incompatible periods/segments, complex buyer cases, stale sources, and disconnected networks;
- make exact-head owner source/product approval a mechanical prerequisite to implementation.

**Non-Goals:**

- implementing collectors, models, APIs, exports, UI, forecasts, alerts, live routing, or paid REALIS access;
- providing legal, tax, credit, financing, eligibility, valuation, timetable, or travel-time advice;
- retaining or redistributing official web/PDF/XLSX bytes where an open reuse right has not been reviewed;
- replacing Change Atlas planning/future-transit provenance or existing LTA source ownership.

## Decisions

### Decision 1: Use one explicit admission registry with accepted and rejected records

**Rationale:** A rejected source is part of the reproducibility contract: recording why REALIS, live arrivals, live routing, and bank marketing rates were excluded prevents later silent reintroduction. Each record carries the same evidence fields, so absence cannot masquerade as evaluation.

**Alternative considered:** Keep narrative notes only. Rejected because machine validation and downstream source identity would remain ambiguous.

### Decision 2: Separate official observations, derived interpretations, and user assumptions

**Rationale:** Official index/rule values, compatible arithmetic changes, and user-entered financing parameters have different authority and confidence. The contract preserves those classes through result metadata and never upgrades a user value into an official fact.

**Alternative considered:** Emit one combined score or cost total. Rejected because it hides missing evidence and creates false precision.

### Decision 3: Preserve immutable releases and compute only across compatible keys

**Rationale:** Quarterly indices can be rebased or revised, pipeline dates move, and legal tables are effective-dated. Every normalized value therefore identifies its release/content hash, effective period, segment/geography, schema, and formula revision. Cross-period changes require identical compatibility keys.

**Alternative considered:** Overwrite with latest values and keep only current rows. Rejected because historical research could not be reproduced.

### Decision 4: Reuse Change Atlas for planning, GLS, and future transport

**Rationale:** Change Atlas already owns lifecycle, timing precision, geometry, authority precedence, retention, and revision semantics for planned changes. Decision intelligence consumes compatible Atlas revisions and keeps aggregate URA pipeline statistics separate from site-level context.

**Alternative considered:** Re-ingest Master Plan, GLS, and planned rail under this programme. Rejected because it creates competing truth and provenance paths.

### Decision 5: Scope affordability to signed effective-dated rules plus explicit local assumptions

**Rationale:** BSD and simple-profile ABSD arithmetic can be deterministic when the instrument date and buyer facts match one signed rule version. Loan-rate, tenure, down payment, and recurring costs remain browser-local assumptions. Complex profiles fail closed and no eligibility or recommendation is inferred.

**Alternative considered:** Promote the old full mortgage/ABSD calculator design. Rejected because it conflicts with the anonymous non-advisory boundary and relies on unstable or eligibility-dependent inputs.

### Decision 6: Label commute as a comparative static-network estimate

**Rationale:** Existing LTA topology and frequency bands can support a reproducible graph with explicit walk, in-vehicle proxy, transfer, and wait assumptions. They cannot prove live journey time. Current and Atlas-backed future graphs remain separate, and OneMap is limited to a bounded validation corpus.

**Alternative considered:** Query OneMap or LTA live arrivals per property. Rejected because token/quota/time dependence and query volume break static-public reproducibility and source safety.

### Decision 7: Default ambiguous web-source rights to metadata-only retention

**Rationale:** data.gov.sg datasets have an explicit open-data licence; URA PMI and IRAS pages do not present an equivalent reviewed grant in this evidence pass. Their policy records retain retrieval metadata, hashes, normalized facts, and URLs only until exact-byte rights are approved.

**Alternative considered:** Commit downloaded pages/PDFs/XLSX files as fixtures. Rejected because source shape can be tested with synthetic fixtures without assuming redistribution rights.

### Decision 8: Require exact-head owner approval before dependent implementation

**Rationale:** Accepted source set, retention posture, affordability scope, and user-facing semantic labels are product/source governance decisions. Approval applies to the reviewed commit so later changes cannot inherit stale signoff.

**Alternative considered:** Treat technical review or this authoring pass as approval. Rejected because the bead and project governance reserve this signoff for the owner.

## Risks / Trade-offs

- **[Risk] Official web schemas or rate tables change without notice** → preserve hashes/releases, validate required fields, and require a new signed rule version before activation.
- **[Risk] Metadata-only retention makes historical re-parsing harder** → persist normalized facts plus retrieval metadata and synthetic contract fixtures; revisit exact-byte retention only through rights review.
- **[Risk] Broad indices are mistaken for property valuation** → label index/median/property evidence distinctly and prohibit cross-series substitution.
- **[Risk] Simple affordability estimates omit important eligibility/remission cases** → enumerate exclusions, suppress totals for complex/incomplete cases, and link the official authority.
- **[Risk] Static commute estimates appear precise** → expose contributors, graph/formula revision, confidence class, and missing frequency; avoid ETA language.
- **[Risk] Aggregate URA pipeline and site-level Atlas records double-count** → never sum the two layers; present aggregate supply and place context separately.

## Migration Plan

1. Obtain independent technical review and exact-head owner source/product signoff.
2. Mark the registry approved only in a follow-up commit that records that signoff; rerun strict spec and trace validation.
3. Sequence dependent features against the signed registry revision and add implementation-specific models/contracts incrementally.
4. Roll back by leaving the registry unapproved or reverting the signed revision; no runtime behavior changes in this gate.

## Open Questions

- **Owner hard gate:** approve or reject the exact-head accepted/rejected source set and product semantics.
- **Rights hard gate:** confirm whether URA PMI and IRAS exact bytes may be retained/redistributed; default remains metadata and normalized facts only.
- No engineering-choice question blocks this proposal; implementation details remain intentionally deferred to dependent changes.
