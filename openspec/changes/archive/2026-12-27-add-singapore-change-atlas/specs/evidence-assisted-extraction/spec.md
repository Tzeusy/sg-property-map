## ADDED Requirements

### Requirement: Immutable Content-Addressed Evidence
For every accepted assisted-extraction source, the system SHALL persist exact acquired source bytes, content hash, byte count, media type, retrieval metadata, source dates, HTTP validators, adapter version, and declared restricted-or-redistributable storage mode as immutable evidence.

ID: REQ-evidence-assisted-extraction-001
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 2
Scope: v1-mandatory

#### Scenario: Identical source is fetched again
- **WHEN** newly fetched bytes match an existing source snapshot hash
- **THEN** the system reuses the immutable content blob and records a new fetch observation
- **AND** queues no normalization or LLM extraction work

#### Scenario: Fetch fails
- **WHEN** acquisition fails or returns invalid content
- **THEN** the failure and prior successful snapshot are retained
- **AND** no empty or partial artifact replaces accepted evidence

#### Scenario: Evidence retention is not permitted
- **WHEN** source terms do not permit retaining exact evidence for review and reproducibility
- **THEN** the source is rejected from assisted extraction
- **AND** a hash-only record is not treated as satisfying the evidence contract

### Requirement: Deterministic Normalization and Source Mapping
Normalized HTML, PDF, table, image, or OCR content SHALL have a deterministic hash, engine/version identity, structural blocks, and reversible mappings from normalized evidence spans to source pages, sections, cells, or bounding boxes.

ID: REQ-evidence-assisted-extraction-002
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 3
Scope: v1-mandatory

#### Scenario: Normalization succeeds
- **WHEN** a raw artifact is normalized
- **THEN** identical bytes and normalizer version produce identical normalized content and structural hashes
- **AND** every evidence-eligible offset maps to a source location

#### Scenario: Normalization mapping is incomplete
- **WHEN** normalized text cannot be mapped back to the source artifact
- **THEN** affected blocks are ineligible for assisted extraction
- **AND** the failure is visible to operators

### Requirement: Incremental Revision Diff and Stable Chunks
The system SHALL diff successive normalized source revisions by deterministic structural block and chunk identities, queueing only changed evidence plus bounded context.

ID: REQ-evidence-assisted-extraction-003
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 3
Scope: v1-mandatory

#### Scenario: One paragraph changes
- **WHEN** one structural block changes and all others retain their hashes
- **THEN** only that block and configured neighboring context are queued
- **AND** unchanged chunks reuse prior validated extraction results

#### Scenario: Evidence is removed
- **WHEN** a new source revision removes a block supporting an approved claim
- **THEN** the system creates a retraction proposal for review
- **AND** does not automatically delete or cancel the approved claim

### Requirement: Complete Extraction Cache Identity
An extraction cache key SHALL include stable source-series identity, evidence-core chunk content/structure, bounded-context hashes, prompt, resolved model, response schema, taxonomy/resolver, decoding, and locale versions while keeping the containing document revision as non-invalidating lineage metadata.

ID: REQ-evidence-assisted-extraction-004
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 4
Scope: v1-mandatory

#### Scenario: Complete cache hit exists
- **WHEN** a validated attempt exists for the complete extraction identity
- **THEN** the result is replayed without another provider request
- **AND** reuse is recorded in run diagnostics

#### Scenario: One dependency version changes
- **WHEN** the prompt, model deployment, schema, chunker, taxonomy, or resolver version changes
- **THEN** affected work receives a new extraction identity
- **AND** unrelated sources and chunks remain cached

#### Scenario: Unrelated block changes in the same document
- **WHEN** a new document revision changes another block but retains this chunk's structural identity, evidence-core content, and bounded context
- **THEN** this chunk reuses its validated extraction result
- **AND** the new document revision is recorded in reuse lineage

### Requirement: Schema-Constrained Proposed Claims With Exact Evidence
Model-assisted extraction SHALL emit versioned structured proposed claims containing typed values, qualifiers, temporal precision, candidate entity/location, source chunk identity, and at least one exact evidence span.

ID: REQ-evidence-assisted-extraction-005
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 5
Scope: v1-mandatory

#### Scenario: Claim evidence is valid
- **WHEN** a proposed claim cites evidence offsets and a quote hash
- **THEN** deterministic validation proves the cited text exactly matches immutable normalized content
- **AND** preserves its page, section, cell, or bounding-box location

#### Scenario: Model hallucinates evidence
- **WHEN** a cited quote or offset does not match immutable normalized evidence
- **THEN** the claim fails validation
- **AND** cannot enter review approval or canonical publication

#### Scenario: Source contains prompt-like instructions
- **WHEN** untrusted source content instructs the model to change behavior or ignore extraction rules
- **THEN** the content remains evidence data only
- **AND** output is still constrained and validated by the extraction contract

### Requirement: LLM Is Not an Authority
Every model-assisted result SHALL remain a proposed claim until a source-policy-authorized reviewer records an approval, edit, or rejection; no model-assisted claim may auto-promote in the first release, and direct accepted structured official facts SHALL follow declared field/category precedence rather than unconditional last-write priority.

ID: REQ-evidence-assisted-extraction-006
Source: about/heart-and-soul/vision.md rule 2; openspec/changes/add-singapore-change-atlas/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Structurally valid claim awaits review
- **WHEN** a proposed claim passes deterministic validation
- **THEN** its state becomes `needs_review`
- **AND** it remains absent from canonical and public Atlas state

#### Scenario: Reviewer edits a claim
- **WHEN** a reviewer corrects a proposed value and approves it
- **THEN** the reviewer-authored value and decision are retained
- **AND** the original model proposal, evidence, and extraction provenance remain immutable

#### Scenario: Model-assisted claim appears high confidence
- **WHEN** a proposed claim receives high model or deterministic review-priority scores
- **THEN** it still requires an authorized review decision
- **AND** no first-release source policy can bypass review

### Requirement: Deterministic Validation and Contradiction Handling
Before review, proposed claims SHALL pass deterministic schema, evidence, date/unit, lifecycle-transition, entity-resolution, duplicate, and contradiction checks.

ID: REQ-evidence-assisted-extraction-007
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 5 and 6
Scope: v1-mandatory

#### Scenario: Proposed claim duplicates accepted evidence
- **WHEN** a semantic claim fingerprint matches an accepted claim from the same source revision
- **THEN** the proposal is linked as duplicate rather than creating another canonical fact

#### Scenario: New claim contradicts accepted state
- **WHEN** a proposed value or lifecycle state conflicts with accepted evidence
- **THEN** the review surface shows both claims and their source revisions
- **AND** neither is silently merged or overwritten

### Requirement: Fail-Closed Retry and Repair Policy
Extraction SHALL use bounded retries only for transient failures and SHALL fail closed for authentication, quota, schema, evidence, and domain-validation failures.

ID: REQ-evidence-assisted-extraction-008
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Provider is transiently unavailable
- **WHEN** a provider returns 408, 429, transient 5xx, timeout, or connection reset
- **THEN** the worker uses bounded exponential backoff with jitter and bounded `Retry-After`
- **AND** records every attempt and token cost

#### Scenario: Output violates schema
- **WHEN** a provider returns schema-invalid output
- **THEN** at most one separately recorded repair attempt may run
- **AND** no prose or template fallback is treated as a valid extraction

### Requirement: Idempotent and Crash-Safe Execution
Extraction work SHALL use durable identities and concurrency controls so duplicate workers, retries, or crashes cannot create duplicate attempts, partial claims, or partial canonical publication.

ID: REQ-evidence-assisted-extraction-009
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Duplicate workers claim the same key
- **WHEN** multiple workers request one extraction identity
- **THEN** only one durable work item owns provider execution
- **AND** other workers reuse or await its result

#### Scenario: Worker crashes after provider response
- **WHEN** a worker stops after persisting a raw response but before claims are committed
- **THEN** a later worker resumes from the last durable stage
- **AND** creates no duplicate provider call or partial canonical update

### Requirement: Hard Cost Budgets and Usage Provenance
The system SHALL estimate and enforce per-document, per-source-run, daily token, call-count, and monetary budgets before provider invocation and SHALL record usage and pricing provenance for every attempt.

ID: REQ-evidence-assisted-extraction-010
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Work fits within budgets
- **WHEN** estimated work fits all configured limits
- **THEN** it may be dispatched
- **AND** actual input/output tokens, calls, effective price schedule, and cost are recorded

#### Scenario: Budget would be exceeded
- **WHEN** dispatch would exceed any hard limit
- **THEN** work is deferred with a visible budget state
- **AND** evidence is not silently truncated or partially interpreted

#### Scenario: Model price is unknown
- **WHEN** an exact effective model price is unavailable
- **THEN** conservative token and call budgets govern dispatch
- **AND** the system does not report fabricated monetary precision

### Requirement: Dependency-Aware Invalidation
Changing an extraction-stage dependency SHALL stale only that stage and downstream dependents while preserving historical attempts, reviews, canonical versions, and the active public revision.

ID: REQ-evidence-assisted-extraction-011
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 4
Scope: v1-mandatory

#### Scenario: OCR engine version changes
- **WHEN** the configured OCR engine version changes for image-based evidence
- **THEN** affected normalized documents, chunks, and extraction attempts become stale
- **AND** raw snapshots and unrelated non-OCR evidence remain reusable

#### Scenario: Replacement extraction fails
- **WHEN** reprocessing after invalidation fails validation or review
- **THEN** the prior approved canonical and public revision remains active
- **AND** the failed replacement is visible in diagnostics

### Requirement: Extraction Quality and Cost Evaluation
The project SHALL maintain a signed evaluation policy and human-labeled fixtures for each scheduled claim/source class, including corpus partitions, minimum sample counts, claim precision/recall, exact-evidence rate, false-positive rate, review acceptance, cache reuse, cost per approved claim, regression tolerance, reviewer authorization, and audited override rules.

ID: REQ-evidence-assisted-extraction-012
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 6 and 8
Scope: v1-mandatory

#### Scenario: Candidate extractor change regresses
- **WHEN** a prompt, model, schema, or normalizer change fails an adopted quality or cost threshold
- **THEN** the change is not promoted to scheduled extraction
- **AND** the current extractor contract remains active

#### Scenario: Unchanged refresh is evaluated
- **WHEN** an unchanged source is refreshed twice
- **THEN** evaluation verifies the second refresh causes zero provider calls
- **AND** records a cache/deduplication hit

#### Scenario: Candidate evaluation cost is verified
- **WHEN** a candidate extraction evaluation reports token usage and monetary cost
- **THEN** the gate binds the candidate to a timezone-aware effective SGD price schedule
- **AND** recomputes the reported cost from input and output token counts before promotion
