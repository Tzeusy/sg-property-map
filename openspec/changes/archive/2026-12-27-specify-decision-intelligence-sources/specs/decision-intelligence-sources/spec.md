## ADDED Requirements

### Requirement: Decision-intelligence source admission registry
The system SHALL admit decision-intelligence inputs only through a versioned registry that records each accepted and rejected candidate's stable identifier and URL, owner, licence and retention posture, schema, coverage, cadence, revision behavior, rate/auth constraints, expected volume, sanitized sample or explicit no-probe rationale, fallback, terms, decision, and rationale.

ID: REQ-decision-intelligence-sources-001
Source: about/heart-and-soul/vision.md#Non-Negotiable Rules
Scope: v1-mandatory

#### Scenario: Complete accepted source is eligible for implementation
- **WHEN** a dependent change references an accepted source record with every required field and compatible signed registry revision
- **THEN** the source is eligible for that dependent change's implementation design
- **AND** the source record remains the authority for collection and retention policy

#### Scenario: Missing or rejected source fails closed
- **WHEN** a source record is absent, incomplete, rejected, stale, or incompatible with the requested signal revision
- **THEN** the dependent signal is unavailable
- **AND** the system does not substitute an unregistered source

#### Scenario: Rejected source is not safe or authorized to probe
- **WHEN** a candidate is rejected because it requires paid/authenticated access, creates ephemeral high-volume traffic, or spans unreviewed commercial hosts
- **THEN** its record carries an explicit no-probe rationale instead of a sample payload
- **AND** validation does not mistake the deliberately absent sample for incomplete feasibility evidence

### Requirement: Exact-head owner source and product approval
The system SHALL require recorded owner source/product approval of the exact reviewed commit before any decision-intelligence source registry is activated or dependent feature implementation begins.

ID: REQ-decision-intelligence-sources-002
Source: openspec/changes/v2-feature-enhancements/proposal.md#Status and Authority
Scope: v1-mandatory

#### Scenario: Technical validation without owner approval
- **WHEN** the registry, fixtures, specs, and technical review pass but exact-head owner approval is absent
- **THEN** the registry status remains `proposed_pending_owner_signoff`
- **AND** dependent implementation remains blocked

#### Scenario: Reviewed head changes after approval
- **WHEN** source decisions, retention posture, formulas, user questions, or caveats change after owner approval
- **THEN** the prior approval is invalid for the changed head
- **AND** new exact-head approval is required

### Requirement: Temporal, segment, geography, provenance, and missing semantics
Every admitted source value and derived result SHALL preserve source/release identity, observed and effective period, compatible segment/geography keys, formula revision, confidence, freshness, limitations, and explicit missing-data state.

ID: REQ-decision-intelligence-sources-003
Source: about/heart-and-soul/vision.md#Non-Negotiable Rules
Scope: v1-mandatory

#### Scenario: Compatible periods produce a derived change
- **WHEN** two official observations have adjacent required periods and identical series, base, segment, and geography keys
- **THEN** the system computes the declared change formula
- **AND** labels the output as derived interpretation rather than an observed property value

#### Scenario: Incompatible or missing evidence is requested
- **WHEN** required periods are non-adjacent, compatibility keys differ, a source missing marker is present, or provenance is incomplete
- **THEN** the result is `unavailable` with a machine-readable reason
- **AND** no zero, imputed value, or nearest-period substitution is emitted

### Requirement: Source-safe snapshot acquisition policy
Every admitted network source SHALL define bulk/snapshot cadence, jitter, rate and concurrency caps, bounded transient retry, `Retry-After`, cooldown, cache/validator reuse, immutable snapshot metadata, and schema-drift behavior no less conservative than repository policy.

ID: REQ-decision-intelligence-sources-004
Source: about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md#Source-safe ingestion
Scope: v1-mandatory

#### Scenario: Source release is unchanged
- **WHEN** a scheduled check observes unchanged validators or content hash
- **THEN** the system reuses the verified snapshot
- **AND** performs no downstream reprocessing or per-record refetch

#### Scenario: Source rate-limits or blocks repeated requests
- **WHEN** a source returns three repeated `403` or `429` responses
- **THEN** the source enters a bounded cooldown for at least 900 seconds
- **AND** the system marks freshness degraded rather than increasing traffic

### Requirement: Rights-safe evidence and sanitized fixtures
The source gate SHALL retain exact source bytes only under a reviewed licence grant and SHALL otherwise retain retrieval metadata, hashes, normalized facts, and source-faithful synthetic fixtures without credentials, personal data, or copied page artifacts.

ID: REQ-decision-intelligence-sources-005
Source: about/craft-and-care/engineering-bar.md#Source Safety Is Correctness
Scope: v1-mandatory

#### Scenario: Open-data reuse rights are recorded
- **WHEN** a source record identifies a reviewed open-data licence and required attribution
- **THEN** immutable source bytes may be retained according to that record
- **AND** attribution and licence metadata travel with published derivatives

#### Scenario: Exact-byte rights are unclear
- **WHEN** a source has no reviewed redistribution grant
- **THEN** exact page, PDF, or XLSX bytes are excluded from repository fixtures and public artifacts
- **AND** only metadata, content hash, normalized facts, and the official URL are retained pending rights approval

### Requirement: Change Atlas reuse for planning and future transport
Decision intelligence SHALL consume compatible versioned Change Atlas outputs for Master Plan, GLS, and planned transport context and SHALL NOT create an independent source/provenance path for the same observations.

ID: REQ-decision-intelligence-sources-006
Source: openspec/changes/add-singapore-change-atlas/design.md#Decision 1: Use a deterministic-first source registry
Scope: v1-mandatory

#### Scenario: Compatible Atlas revision is available
- **WHEN** place-level planning, GLS, or future-transport context is requested and a compatible Atlas revision exists
- **THEN** the signal references that Atlas revision, lifecycle, timing precision, geometry method, provenance, and confidence
- **AND** aggregate URA pipeline evidence remains a separate non-additive layer

#### Scenario: Compatible Atlas revision is absent
- **WHEN** future place context is requested without a compatible Atlas revision
- **THEN** the future-context result is unavailable
- **AND** the system does not refetch the underlying planning or transport source independently

### Requirement: Non-advisory effective-dated cost estimates
The system SHALL derive educational BSD/ABSD and loan-payment estimates only from signed effective-dated official rule versions and explicit browser-local user assumptions, while distinguishing official rules from user inputs and excluding legal, tax, credit, eligibility, and financing advice.

ID: REQ-decision-intelligence-sources-007
Source: about/heart-and-soul/vision.md#Non-Negotiable Rules
Scope: v1-mandatory

#### Scenario: Complete simple buyer case is calculated
- **WHEN** one signed rule version covers the instrument date and the dutiable value, simple buyer profile, and property count are complete
- **THEN** the system applies the declared progressive BSD and simple-profile ABSD formulas
- **AND** reports rule version, included/excluded costs, assumptions, the official floor-to-dollar/minimum-duty rounding basis, limitations, and official links

#### Scenario: Signed ABSD matrix says not applicable
- **WHEN** the complete simple buyer profile matches a signed matrix entry that explicitly says ABSD is not applicable
- **THEN** the ABSD result is `not_applicable` with a duty of S$0
- **AND** the minimum-duty rule is not applied to create a charge

#### Scenario: Complex or incomplete buyer case is supplied
- **WHEN** joint profiles conflict, a treaty/remission/trust/entity/mixed-use case is indicated, required values are missing, or no signed rule version covers the date
- **THEN** the system returns `needs_professional_review` without a total
- **AND** no nearest-rate, eligibility, or remission inference is made

#### Scenario: Financing sensitivity is requested
- **WHEN** the user supplies purchase price, down payment, annual interest-rate assumption, and tenure
- **THEN** the system computes the declared annuity formula and explicit sensitivity variants
- **AND** labels every financing input and result as user-assumption-derived and browser-local

#### Scenario: Financing assumptions are invalid
- **WHEN** a value is negative, down payment exceeds purchase price, annual interest rate is negative, or tenure is not a positive whole number of months
- **THEN** the dependent financing result is `unavailable` with a machine-readable reason
- **AND** the system does not clamp, infer, or silently repair the user input
