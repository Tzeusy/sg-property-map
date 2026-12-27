## ADDED Requirements

### Requirement: Versioned Change Events
The system SHALL preserve stable future-change events and source-backed versions for Singapore planning, housing, transport, amenity, facility, and major infrastructure changes.

ID: REQ-future-change-atlas-001
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Source publishes a new event
- **WHEN** an accepted official source publishes a previously unknown change
- **THEN** the system creates a stable event and a source-backed version
- **AND** records category, owner, raw status, canonical lifecycle state, source release, and limitations

#### Scenario: Source revises an existing event
- **WHEN** a later accepted release changes an event's status, timing, capacity, or location
- **THEN** the system closes or supersedes the prior version and creates a new version
- **AND** preserves both versions for historical as-of inspection

#### Scenario: Event is delayed or cancelled
- **WHEN** an accepted source publishes a delay, cancellation, or supersession
- **THEN** the event receives that lifecycle state in a new version
- **AND** the prior published state remains inspectable

### Requirement: Knowledge Time and World Time
Every event version SHALL preserve source publication, observation/fetch, acceptance, canonical transaction-valid, source-world/effective, and public-revision activation times as distinct fields.

ID: REQ-future-change-atlas-002
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Historical as-of query
- **WHEN** an operator or export requests Atlas state as known on a past date
- **THEN** only evidence accepted by that knowledge date is returned
- **AND** later revisions are excluded

#### Scenario: Expected delivery differs from publication date
- **WHEN** a source published in 2026 describes delivery in the 2030s
- **THEN** `source_published_at` records the supported 2026 publication date while observation, acceptance, and activation retain their actual independent dates
- **AND** expected delivery remains a separate decade-precision interval

#### Scenario: Review and correction occur after retrieval
- **WHEN** evidence is fetched on day 1, approved on day 5, publicly activated on day 6, and corrected on day 10
- **THEN** each timestamp and version boundary remains separately queryable
- **AND** an as-of query does not expose the claim before the applicable acceptance or public-activation boundary

### Requirement: Temporal Precision and Uncertainty
The system SHALL preserve source-supported date ranges and precision values and SHALL NOT convert approximate, conditional, or absent timing into an exact date.

ID: REQ-future-change-atlas-003
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Source provides a year range
- **WHEN** a source states that delivery is expected from 2030 through 2034
- **THEN** the stored event version preserves that range
- **AND** does not select a single representative year as the source fact

#### Scenario: Source provides no reliable date
- **WHEN** a useful event has no bounded delivery date
- **THEN** its timing is recorded as unknown or unscheduled
- **AND** it is not assigned to a dated horizon by inference

### Requirement: Geometry Provenance and Resolution
The system SHALL preserve source-supported point, line, and polygon geometries without collapsing them to a common shape, and each geometry version SHALL identify role, method, precision, coordinate reference system, source evidence, and review state.

ID: REQ-future-change-atlas-004
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Official polygon is available
- **WHEN** an accepted source publishes a site polygon
- **THEN** the polygon is stored with `official_gis` geometry provenance
- **AND** its source release and plan version remain linked

#### Scenario: Only an address is available
- **WHEN** an accepted event source provides an address but no boundary
- **THEN** any geocoded result is stored as a point with derived provenance
- **AND** no surrounding parcel or buffer is stored as an official boundary

#### Scenario: Geometry cannot be resolved
- **WHEN** useful event facts have no reliable location
- **THEN** the event may remain non-spatial
- **AND** the system does not fabricate geometry

#### Scenario: Derived geometry is reconstructed
- **WHEN** missing geometry is reconstructed from an approved official coordinate, parcel join, geocode, georeferenced map, site plan, or reviewed digitisation
- **THEN** the geometry records an explicit derived evidence class, method, source artifact or map reference, CRS, precision, representative positional accuracy, and deterministic validation results
- **AND** Singapore bounds, geometry family, topology, and source linkage are validated before review
- **AND** address geocoding remains a point and does not fabricate a parcel or buffer

#### Scenario: Derived geometry awaits review
- **WHEN** a parcel match, geocode, digitisation, or other derived geometry passes deterministic validation
- **THEN** it remains quarantined and cannot use `not_required` review state
- **AND** only a source-policy-authorized geometry reviewer may approve or reject it
- **AND** the immutable decision retains reviewer identity, role, reason, time, and the candidate evidence snapshot

#### Scenario: Geometry is corrected
- **WHEN** a reviewed geometry is corrected or superseded
- **THEN** the successor explicitly links the prior geometry version
- **AND** prior accepted geometry and its knowledge interval remain inspectable rather than being overwritten

### Requirement: Separate Commitment and Geometry Confidence
The system SHALL model project commitment separately from source, extraction, date, and geometry confidence.

ID: REQ-future-change-atlas-005
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 6 and 7
Scope: v1-mandatory

#### Scenario: Concept map has precise digitisation
- **WHEN** a conceptual plan is accurately digitised from an official map
- **THEN** its geometry may have recorded positional precision
- **AND** its commitment remains concept or study rather than committed construction

#### Scenario: Committed project has approximate geometry
- **WHEN** an awarded or under-construction project has only an approximate point
- **THEN** its commitment remains source-supported
- **AND** its geometry remains labeled approximate

### Requirement: Source Registry and Safe Acquisition
Every Atlas source series SHALL have an approved policy covering owner, identifier, licence, cadence, revision behavior, expected schema/media, geometry availability, collection limits, fallback policy, and permitted extraction path.

ID: REQ-future-change-atlas-006
Source: about/heart-and-soul/vision.md rule 4; openspec/changes/add-singapore-change-atlas/design.md Decision 1
Scope: v1-mandatory

#### Scenario: Approved bulk source refreshes
- **WHEN** a scheduled approved bulk source is due
- **THEN** the system acquires one bounded snapshot according to its source policy
- **AND** applies cache, retry, and cooldown behavior declared for that source

#### Scenario: Source is not approved
- **WHEN** a candidate source lacks accepted licence, provenance, or collection policy
- **THEN** it is not ingested into canonical or public Atlas state
- **AND** the rejection or unresolved gate is recorded

#### Scenario: Accepted official sources disagree
- **WHEN** two accepted deterministic official sources publish conflicting values and no registry precedence resolves that field
- **THEN** both source observations are preserved and the conflict requires review
- **AND** canonical state is not selected by retrieval order or last write

### Requirement: Canonical Publication Uses Accepted Evidence Only
Canonical Atlas state and public artifacts SHALL contain only deterministic authoritative facts or reviewed and approved claims, with complete source and transformation lineage.

ID: REQ-future-change-atlas-007
Source: about/heart-and-soul/vision.md rules 1 and 2; openspec/changes/add-singapore-change-atlas/design.md Decisions 6 and 9
Scope: v1-mandatory

#### Scenario: Candidate claim is pending review
- **WHEN** a claim remains proposed, validation-failed, rejected, or needs review
- **THEN** it is absent from canonical Atlas state and public artifacts

#### Scenario: Candidate publication fails verification
- **WHEN** an Atlas export fails contract, integrity, parity, or provenance verification
- **THEN** the candidate revision is not activated
- **AND** the previous verified public revision remains active

### Requirement: Bounded Static Atlas Contracts
The static publication SHALL expose a compact event index and category-, time-, and viewport-bounded event and planning geometry artifacts with contract versions, hashes, revision identity, provenance, and capability metadata.

ID: REQ-future-change-atlas-008
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 9
Scope: v1-mandatory

#### Scenario: Client requests a supported viewport
- **WHEN** the static client requests Future-context evidence for a supported category, horizon, and viewport
- **THEN** it loads only the bounded artifacts required for that view
- **AND** does not download the complete nationwide planning layer

#### Scenario: Atlas capability is unavailable
- **WHEN** a verified active manifest does not support the Atlas contract
- **THEN** the capability is reported unsupported
- **AND** no private/live API fallback is used

### Requirement: Atlas Diagnostics and Reconciliation
Operators SHALL be able to reconcile each public event from source release through normalization, extraction or deterministic parsing, review, canonical versions, geometry, and static artifact.

ID: REQ-future-change-atlas-009
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 2, 8, and 9
Scope: v1-mandatory

#### Scenario: Operator inspects public event lineage
- **WHEN** an operator selects a public Atlas event version
- **THEN** diagnostics identify every source, processing version, review decision, canonical record, and exported artifact that produced it

#### Scenario: Source revision removes evidence
- **WHEN** a later source no longer contains evidence supporting an accepted fact
- **THEN** diagnostics create a reviewable retraction or contradiction state
- **AND** do not silently delete the public fact
