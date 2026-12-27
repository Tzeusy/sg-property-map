## ADDED Requirements

### Requirement: Future Context Presents Facts Without Price Inference
The public product SHALL provide a `Future context` research lens for published planning and infrastructure facts and SHALL NOT calculate, display, imply, rank, or colour locations by future price, PSF, uplift, appreciation, investment return, valuation, or causal price contribution.

ID: REQ-future-context-experience-001
Source: about/heart-and-soul/vision.md rule 2; openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Visitor opens Future context
- **WHEN** a visitor activates the Future context lens
- **THEN** the map shows available published future-change evidence
- **AND** no projected price, projected PSF, uplift percentage, investment score, or future-value rank is displayed

#### Scenario: Source describes a benefit
- **WHEN** an official source describes a planned amenity, infrastructure asset, density change, or housing supply
- **THEN** the product reports the published fact and its location/time context
- **AND** does not translate that fact into a price effect

### Requirement: Future Context Is a Separate Research Lens
Future context SHALL be distinct from transaction-price, PSF, and priority-match heatmaps and SHALL preserve the visitor's prior supported research state while active.

ID: REQ-future-context-experience-002
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Visitor switches from PSF to Future context
- **WHEN** a PSF heatmap is active and the visitor activates Future context
- **THEN** the PSF heatmap is visually suspended and future-change geometry and legend appear
- **AND** the prior PSF filters remain unchanged

#### Scenario: Visitor exits Future context
- **WHEN** the visitor returns to price evidence
- **THEN** the previously active supported heatmap and filters are restored
- **AND** Future-context geometry is removed

### Requirement: Planning Horizon Is Distinct From Evidence As-Of
The lens SHALL expose explicit supported planning horizons while separately showing source publication, extraction, effective, and revision dates.

ID: REQ-future-context-experience-003
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 7 and 10
Scope: v1-mandatory

#### Scenario: Visitor selects a horizon
- **WHEN** a visitor selects Now, 2028, 2030, 2035, Later, or another supported milestone
- **THEN** the map and facts update to applicable evidence
- **AND** evidence as-of and expected-delivery dates remain separately labeled

#### Scenario: Event has a delivery window
- **WHEN** an event is applicable to a selected horizon and has a multi-year or approximate window
- **THEN** the complete supported window and precision are shown
- **AND** no exact date is inferred

#### Scenario: Event has no reliable date
- **WHEN** an event has unknown or unscheduled timing
- **THEN** it appears only in an undated or Later group
- **AND** is not assigned to a dated milestone by inference

### Requirement: Lifecycle and Uncertainty Are Visible Without Colour Alone
Every rendered item SHALL expose lifecycle, expected timing precision, last-verified date, and geometry resolution through text and non-colour styling.

ID: REQ-future-context-experience-004
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Multiple lifecycle states render
- **WHEN** concept, announced, awarded, under-construction, operational, delayed, or cancelled items are visible together
- **THEN** each state has a text label and distinct solid, dashed, outlined, hatched, or equivalent treatment
- **AND** colour is not the only differentiator

#### Scenario: Commitment differs within one lifecycle state
- **WHEN** items share a lifecycle state but have different source-supported commitment levels
- **THEN** commitment is exposed as a separate fact
- **AND** is not substituted for the lifecycle label

#### Scenario: Approximate geometry renders
- **WHEN** an event uses geocoded, digitised, or derived geometry
- **THEN** the map and facts surface label it approximate and name its method
- **AND** do not present it as an official boundary

### Requirement: Selected Location Explains What May Change Nearby
Focusing a canonical property or known place SHALL expose a `What may change nearby` surface containing factual event relationships, status, timing, capacity, geometry, provenance, and limitations.

ID: REQ-future-context-experience-005
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Nearby evidence is available
- **WHEN** a focused location has applicable future-change events
- **THEN** the surface lists each event's category, lifecycle, expected timing, spatial relationship, published facts, source, as-of date, and uncertainties
- **AND** makes no claim that the event will raise or lower prices

#### Scenario: Distance is displayed
- **WHEN** both the location and event have reliable geometry
- **THEN** the surface states the distance and whether it is point-to-point, nearest-boundary, or another documented basis

#### Scenario: No evidence is found
- **WHEN** no published event is available for the selected scope
- **THEN** the surface says no published Future-context evidence was found
- **AND** does not claim that no future plans exist

#### Scenario: Multiple events are ordered
- **WHEN** several events apply
- **THEN** default ordering follows documented lifecycle commitment, expected window, category, and distance rules
- **AND** is not described as impact, importance, or price potential

### Requirement: Comparison Uses Aligned Facts Without a Composite Score
The public product SHALL compare selected properties or places using aligned horizons, categories, spatial scopes, units, provenance, and coverage without producing a future-potential rank or score.

ID: REQ-future-context-experience-006
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Visitor compares locations
- **WHEN** two or more locations are compared
- **THEN** aligned rows show available supply, transport, land-use, amenity/facility, timing, lifecycle, and source-coverage facts
- **AND** each location uses the same selected horizon and filters

#### Scenario: Evidence coverage differs
- **WHEN** locations have different plan versions, dates, geometry resolution, or source coverage
- **THEN** the comparison exposes the mismatch
- **AND** does not imply that fewer published events means lower potential

### Requirement: Mobile Future Context Uses One Touch-Safe Surface
On mobile, Future context SHALL use mutually exclusive map-surface orchestration, a safe-area-aware horizon control, and a touch-safe facts sheet without requiring desktop dragging or hover.

ID: REQ-future-context-experience-007
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Visitor opens Future context on mobile
- **WHEN** the lens opens on a mobile control surface
- **THEN** conflicting map sheets close according to existing exclusivity behavior
- **AND** horizon controls and the state legend remain reachable with targets at least 44 CSS pixels

#### Scenario: Visitor selects an event on mobile
- **WHEN** the visitor taps event geometry or its synchronized list item
- **THEN** a scrollable facts sheet opens and may expand to full height
- **AND** every hover-visible fact is also available through touch and text

### Requirement: Future Context Is Keyboard and Screen-Reader Operable
Future-context controls, horizons, event items, legends, facts, and provenance SHALL be operable without a pointer and SHALL provide a textual equivalent for map-only information.

ID: REQ-future-context-experience-008
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Visitor navigates events by keyboard
- **WHEN** a visitor uses only a keyboard
- **THEN** every visible event is reachable through map focus or the synchronized facts list
- **AND** activation opens the same evidence as pointer or touch activation

#### Scenario: Horizon changes
- **WHEN** a visitor changes horizon by arrow key or another supported control
- **THEN** the selected value is exposed accessibly and a polite settled-state update announces the horizon and result count
- **AND** focus remains on the initiating control

#### Scenario: Reduced motion is requested
- **WHEN** a visitor prefers reduced motion
- **THEN** horizon and geometry updates occur without sweeping, pulsing, or non-essential motion

### Requirement: Point-of-Decision Provenance and Degradation
Every Future-context dataset and event SHALL make source owner, source reference, release/version, relevant dates, normalization/review basis, geometry resolution, coverage, freshness, and limitations inspectable from the same research surface.

ID: REQ-future-context-experience-009
Source: about/heart-and-soul/vision.md rule 2; openspec/changes/add-singapore-change-atlas/design.md Decisions 9 and 10
Scope: v1-mandatory

#### Scenario: Visitor inspects event evidence
- **WHEN** a visitor requests source details
- **THEN** the event surface identifies the official source, release, dates, transformation/review basis, and limitations
- **AND** does not require a detached methodology page for essential caveats

#### Scenario: Source is stale or degraded
- **WHEN** an affected source is stale, unavailable, incompatible, or served from a verified fallback
- **THEN** affected events and summaries expose that state
- **AND** the product does not present them as current or complete

#### Scenario: Capability is unsupported
- **WHEN** the active static manifest lacks compatible Future-context artifacts
- **THEN** the affordance is absent
- **AND** the client does not call a private/live API or fabricate a supported empty state

### Requirement: Future-Context State Is Browser-Local and Portable
The selected lens, horizon, category/lifecycle filters, spatial scope, and comparison selections SHALL remain browser-local public research state and SHALL be portable through supported share/export contracts without private identifiers.

ID: REQ-future-context-experience-010
Source: about/heart-and-soul/vision.md rule 1; openspec/changes/align-housing-price-north-star/design.md Decision 5
Scope: v1-mandatory

#### Scenario: Visitor returns in the same browser
- **WHEN** supported Future-context settings were previously saved
- **THEN** they restore before evidence renders
- **AND** no server profile is requested

#### Scenario: Visitor shares Future context
- **WHEN** the visitor creates a supported share URL or exported view
- **THEN** it includes the lens and supported filters
- **AND** excludes private-user identifiers and backend state

#### Scenario: Shared state contains unsupported values
- **WHEN** imported state contains an unsupported horizon, filter, or schema version
- **THEN** explicit defaults replace unsupported fields
- **AND** material restoration differences are identified

### Requirement: Future Context Has Explicit Performance and Failure States
Future-context startup, horizon changes, viewport changes, location selection, and comparison SHALL have adopted payload, latency, memory, and storage budgets plus visible cached, loading, degraded, offline, and retry states.

ID: REQ-future-context-experience-011
Source: openspec/changes/define-public-map-performance-budgets/design.md #Decisions; openspec/changes/add-singapore-change-atlas/design.md Decisions 9 and 10
Scope: v1-mandatory

#### Scenario: Horizon data is loading
- **WHEN** a horizon or viewport requires uncached artifacts
- **THEN** the prior verified map state remains visible with a non-blocking updating state
- **AND** duplicate requests are suppressed

#### Scenario: Artifact load fails
- **WHEN** a required Future-context artifact cannot be loaded or verified
- **THEN** the affected surface exposes a retryable degraded state
- **AND** does not display partial evidence as complete
