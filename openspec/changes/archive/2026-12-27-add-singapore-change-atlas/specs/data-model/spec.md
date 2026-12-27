## MODIFIED Requirements

### Requirement: PostgreSQL-first database access and migrations
The system SHALL use PostgreSQL-first SQLAlchemy and Alembic patterns across the data model. Dedicated tables whose names begin with `change_atlas_` SHALL use PostgreSQL/PostGIS range, geometry, GiST, and exclusion-constraint features required by the adopted bitemporal Atlas contract.

ID: REQ-data-model-042
Source: openspec/specs/data-model/spec.md#PostgreSQL-first database access and migrations; openspec/changes/add-singapore-change-atlas/design.md Decision 7
Scope: v1-mandatory

#### Scenario: Atlas persistence uses its required database features
- **WHEN** a Change Atlas migration or query is written
- **THEN** its dedicated `change_atlas_*` tables use PostgreSQL `TSTZRANGE` and `DATERANGE`, PostGIS geometry in EPSG:4326, GiST indexes, and `btree_gist` exclusion constraints where required by the accepted contract
- **AND** shared and non-Atlas tables remain PostgreSQL-first without a separate SQLite compatibility guarantee

#### Scenario: Atlas history remains independently reversible
- **WHEN** the Atlas migration is upgraded from its parent, downgraded to its parent, and upgraded again against disposable PostgreSQL/PostGIS
- **THEN** all dedicated Atlas tables, checks, foreign keys, range indexes, spatial indexes, and exclusion constraints are created, removed, and recreated coherently
- **AND** shared PostGIS and `btree_gist` extensions remain installed on downgrade

### Requirement: Change Atlas bitemporal persistence graph
The system SHALL persist immutable source releases separately from fetch observations, stable events separately from their bitemporal versions, and multi-source event-version lineage in a relational association table. It SHALL preserve milestones, inter-event relationships, point/line/polygon geometry versions, and polygon-only planning-parcel versions in dedicated Atlas tables.

ID: REQ-data-model-046
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 2 and 7
Scope: v1-mandatory

#### Scenario: One release is observed repeatedly
- **WHEN** identical accepted source bytes are fetched more than once
- **THEN** one content-addressed source release is linked to multiple fetch observations
- **AND** each observation retains its own retrieval outcome and time
- **AND** releases retain official release identity, retention/storage mode, source schema and adapter revisions, content fingerprint, byte/media/artifact metadata, and supported publication/effective dates
- **AND** observations retain a durable key, requested and final URLs, response status and bytes, validators, and coherent failure diagnostics
- **AND** successful observations require a `2xx` response, not-modified observations require `304`, and failures require diagnostics while permitting an absent response status
- **AND** source releases and fetch observations are append-only evidence whose rows reject update and deletion after insertion

#### Scenario: An event version combines accepted sources
- **WHEN** multiple accepted releases support one canonical event version
- **THEN** each release is linked through `change_atlas_event_version_sources`
- **AND** every link identifies a successful or not-modified fetch observation for that same source and release
- **AND** persistence-ready source-link DTOs require the resolved aware evidence observation time so application validation can enforce evidence chronology
- **AND** every linked observation occurred no later than acceptance and the beginning of the knowledge period
- **AND** every evidence locator is a non-empty object, using `{"scope":"whole_release"}` when the complete release is the evidence
- **AND** an accepted or review-not-required version cannot commit without at least one such link
- **AND** concurrent acceptance, source-link, geometry, and parent-version writes serialize on sorted event-version advisory locks before deferred lineage and chronology validation
- **AND** source lineage is not represented only by an unvalidated JSON list
- **AND** accepted event facts and their existing source links reject insertion, update, and deletion
- **AND** accepted parent versions reject milestone and relationship insertion, update, reassignment, and deletion
- **AND** accepted geometry rejects update and deletion
- **AND** only the upper bound of an open knowledge or public-activation period may be closed in place; corrected facts require a successor version

#### Scenario: Event facts retain ownership and source wording
- **WHEN** an Atlas event version is stored
- **THEN** it retains owner code and name, structured limitations, and non-empty raw source status wording
- **AND** commitment, lifecycle taxonomy, capacity, and capacity unit remain independently represented

#### Scenario: A version supersedes prior state
- **WHEN** an event version identifies a superseded version
- **THEN** the referenced version belongs to the same stable event
- **AND** a version cannot supersede itself
- **AND** the referenced version has a lower version number
- **AND** event-version identity and order fields are immutable after insertion, so revisions create new rows instead of rewriting `id`, stable event, version number, or supersession lineage
- **AND** accepted or review-not-required historical versions cannot be de-accepted, substantively rewritten, or deleted
- **AND** an accepted version's knowledge lower bound is immutable and its open upper bound may close once; public activation may be added once after acceptance and its lower bound remains immutable while its open upper bound may close once
- **AND** canonical creation stages a nonaccepted version, inserts all source links, milestones, relationships, and geometry lineage, and then accepts the version in the same transaction so deferred validation observes a complete graph
- **AND** once a parent is accepted or review-not-required, source lineage rejects insertion, reassignment, and deletion even after a no-op parent update or permitted temporal-range closure
- **AND** once a parent is accepted or review-not-required, new geometry lineage cannot be appended; concurrent geometry insertion and parent acceptance serialize on the parent row so geometry-first ordering completes before acceptance and acceptance-first ordering rejects the late insert
- **AND** inserting an initially accepted parent before its source links is invalid ordering and those later links are rejected
- **AND** a later deterministic release whose normalized event is unchanged leaves the accepted version and its sealed source links untouched, while a changed event stages a successor with the new release lineage
- **AND** source-link mutation locks affected parent rows in stable order before checking acceptance, so concurrent acceptance and lineage mutation serialize without reopening accepted lineage
- **AND** milestone and relationship mutation locks old and new parent rows in stable order before checking acceptance, so acceptance-first child writes wait then reject while child-first acceptance waits then commits after the child without deadlock
- **AND** the same-event foreign key is checked immediately and concurrent invalid target mutation fails without inverse row/advisory lock ordering

#### Scenario: Spatial truth preserves geometry family
- **WHEN** an event version has supported point, line, or polygon evidence
- **THEN** its GeoJSON-facing geometry family agrees with the stored EPSG:4326 PostGIS geometry family
- **AND** application geometry is finite, two-dimensional, bounded to WGS84, and structurally valid GeoJSON
- **AND** stored geometry is non-empty, two-dimensional, valid, bounded to WGS84, and planning-parcel polygons are valid
- **AND** each geometry identifies its exact linked source release and fetch observation, evidence locator, plan version, source CRS EPSG code, method, precision, confidence, and review chronology
- **AND** approved geometry evidence is observed no later than review, review-not-required geometry evidence is observed no later than acceptance, and neither observation postdates geometry knowledge
- **AND** an accepted geometry's knowledge begins no earlier than its own acceptance or its parent event-version knowledge
- **AND** a non-spatial event version declares `non_spatial` and has no geometry row
- **AND** planning-parcel versions accept only polygon or multipolygon geometry and retain equivalent source observation, CRS, method, precision, confidence, and evidence provenance
- **AND** a planning parcel's observation does not postdate its knowledge, and public activation when present does not precede that knowledge
- **AND** accepted or review-not-required geometry rows for the same event version and role cannot have overlapping knowledge periods while unaccepted proposals may overlap

#### Scenario: Independent time boundaries are queried
- **WHEN** Atlas state is queried as known, effective in the source world, or publicly active at a historical instant
- **THEN** knowledge, effective, and public-activation ranges are independently queryable
- **AND** accepted knowledge begins no earlier than acceptance
- **AND** public activation, when present, begins no earlier than both acceptance and knowledge
- **AND** bounded event and milestone delivery periods have finite lower and upper bounds
- **AND** retrieval observations and source publication time remain separate evidence timestamps
- **AND** GiST indexes support geometry effective-time plus planning-parcel effective-time and public-activation as-of predicates in addition to knowledge-time and spatial predicates
