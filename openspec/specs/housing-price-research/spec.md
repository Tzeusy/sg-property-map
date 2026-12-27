# Housing Price Research

## Purpose

Defines the anonymous public Singapore housing-price and preference research experience, its Sale/Rent decision context, browser-local personal state, provenance requirements, verifiable publication boundary, and explicit exclusion of live-listing capabilities.

## Requirements

### Requirement: Public Housing-Price Decision Purpose
The public product SHALL help people decide where and what to buy or rent in Singapore using durable transaction, property, and place evidence rather than live marketplace inventory.

ID: REQ-housing-price-research-001
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #Before and Adopted Vision Language
Scope: v1-mandatory

#### Scenario: Visitor begins public research
- **WHEN** an anonymous visitor opens the public product
- **THEN** the available primary journeys are Sale/Rent price research, place exploration, priority match, property comparison, and evidence explanation

### Requirement: Sale and Rent Evidence Context
The public product SHALL use "Sale" and "Rent" as decision contexts and SHALL resolve each context to the corresponding transaction evidence without implying availability of live listings.

ID: REQ-housing-price-research-002
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Decision 3: Use Sale/Rent as public context, never listing mode
Scope: v1-mandatory

#### Scenario: Visitor selects a decision context
- **WHEN** a visitor selects Sale or Rent
- **THEN** price, PSF, trends, filters, comparisons, and explanatory copy use the corresponding transaction dataset and context

#### Scenario: Requested context lacks evidence
- **WHEN** the selected Sale or Rent context has no evidence for the current property, place, or filters
- **THEN** the public product shows an explicit no-evidence state without substituting the other context or presenting live listings

### Requirement: Browser-Local Preference and Priority Match
The public product SHALL let a visitor express housing priorities and SHALL explain how published property and place evidence fits those priorities without requiring a server-owned profile.

ID: REQ-housing-price-research-003
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Decision 4: Keep personal public context browser-local
Scope: v1-mandatory

#### Scenario: Visitor changes priorities
- **WHEN** a visitor changes a priority, weight, or preset
- **THEN** the visible match context updates from published evidence and the personal input remains browser-local

#### Scenario: Evidence cannot support a priority
- **WHEN** published data cannot evaluate a selected priority for a property or place
- **THEN** the match explanation marks that dimension unavailable instead of assigning an invented or silently neutral score

### Requirement: Place-First Exploration
The public product SHALL let visitors explore Singapore places through price, accessibility, amenity, transport, planning, and other published context without requiring a listing result.

ID: REQ-housing-price-research-004
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Visitor focuses a place
- **WHEN** a visitor selects or navigates to a known place or map area
- **THEN** the product presents the available Sale/Rent price and contextual evidence for that place independently of live listing inventory

### Requirement: Comparable Property Evidence
The public product SHALL support comparing multiple canonical properties using consistent Sale/Rent price, PSF, time, and priority-match context.

ID: REQ-housing-price-research-005
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Visitor compares properties
- **WHEN** a visitor adds two or more canonical properties to a comparison
- **THEN** each property is shown with aligned metrics, periods, units, provenance access, and explicit missing-data states

#### Scenario: Comparison inputs are not equivalent
- **WHEN** compared properties have different evidence periods, segments, or coverage
- **THEN** the product identifies the mismatch and does not imply a like-for-like comparison without qualification

### Requirement: Decision Evidence Provenance
Every public price, trend, score, match, and comparison SHALL make its source, time context or freshness, transformation or aggregation basis, and known limitation inspectable from the decision surface.

ID: REQ-housing-price-research-006
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Decision 5: Require explainable provenance at the point of decision
Scope: v1-mandatory

#### Scenario: Visitor inspects a decision signal
- **WHEN** a visitor requests an explanation for a displayed metric, score, match, or comparison
- **THEN** the product identifies the source dataset, applicable period or freshness, derivation basis, and known caveat for that signal

#### Scenario: Published evidence is stale or degraded
- **WHEN** a source, export, or derived dataset is stale, unavailable, or degraded
- **THEN** the affected public surface exposes that state and avoids presenting the result as current or complete

### Requirement: Public Research State Boundary
The public product SHALL keep priorities, weights, comparison selections, map context, saved research views, and onboarding state in browser-local storage and SHALL NOT require authentication or server persistence for those journeys.

ID: REQ-housing-price-research-007
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Decision 4: Keep personal public context browser-local
Scope: v1-mandatory

#### Scenario: Visitor returns in the same browser
- **WHEN** a visitor revisits after changing public research state
- **THEN** the product restores the available state from that browser without requesting an account or backend profile

#### Scenario: Browser storage is unavailable
- **WHEN** browser-local persistence is unavailable, denied, or cleared
- **THEN** the public journeys remain usable with defaults and the product does not silently fall back to server persistence

### Requirement: Listing-First Public Capabilities Excluded
The public product SHALL NOT expose live listing search, portal-monitoring status, listing-change alerts, listing detail or shortlist actions, marketplace search exits, or listing-first vocabulary.

ID: REQ-housing-price-research-008
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #What This Project Is Not
Scope: v1-mandatory

#### Scenario: Visitor uses any public journey
- **WHEN** the public product renders navigation, actions, results, empty states, or explanatory copy
- **THEN** no live-listing, portal-monitoring, listing-alert, shortlist, marketplace-exit, or listing-mode capability is offered or implied

### Requirement: Durable and Verifiable Publication
Public analytical evidence SHALL derive from PostgreSQL-backed transaction, canonical-property, geodata, provenance, and operational records through source-safe ingestion and revisioned, contract-validated, parity-verified static publication.

ID: REQ-housing-price-research-009
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Decision 6: Preserve static-public and operator-owned publication contracts
Scope: v1-mandatory

#### Scenario: Operator publishes public evidence
- **WHEN** an operator refreshes and publishes the public product datasets
- **THEN** only validated, revisioned artifacts are activated and their provenance remains traceable to durable persisted inputs

#### Scenario: Candidate publication fails verification
- **WHEN** contract, integrity, capability, or parity verification fails for a candidate revision
- **THEN** the candidate is not activated and the previously active verified revision remains available

### Requirement: Observed Evidence and Derived Interpretation Are Distinct
The public product SHALL distinguish observed transaction evidence from derived interpretation and SHALL NOT present a forecast, automated valuation, or predicted future price without a separately adopted specification for evidence, uncertainty, and user-visible limitations.

ID: REQ-housing-price-research-010
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #Reproducible Analysis Rule
Scope: v1-mandatory

#### Scenario: Visitor views price evidence and interpretation
- **WHEN** a public surface shows observed transactions alongside an aggregate, score, trend, or other derived interpretation
- **THEN** the surface labels which values are observed and which are derived and exposes the applicable method and limitations

#### Scenario: No approved forecasting contract exists
- **WHEN** the public product explains current or historical housing prices
- **THEN** it does not label any result as a forecast, valuation, or predicted future price

### Requirement: Decision Support Preserves Human Responsibility
The public product SHALL present sourced housing evidence and explainable analysis as decision support and SHALL NOT provide negotiation direction, legal or financing advice, or execute a property transaction on a visitor's behalf.

ID: REQ-housing-price-research-011
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/doctrine-amendment.md #Before and Adopted Vision Language
Scope: v1-mandatory

#### Scenario: Visitor uses evidence to consider a transaction
- **WHEN** a visitor inspects a price, trend, comparison, priority match, or explanatory research output
- **THEN** the product presents the output as evidence with its applicable caveats and does not present it as negotiation direction, legal advice, financing advice, or an executed transaction decision
