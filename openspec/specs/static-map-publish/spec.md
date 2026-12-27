# Static Map Publish

## Purpose

Defines the CLI workflow and artifact contracts for exporting the public map datasets from the live application database into static artifacts suitable for GitHub Pages hosting.

## Requirements

### Requirement: Public map export CLI
The system SHALL provide a CLI workflow that exports the public map datasets from the live application database into static artifacts suitable for GitHub Pages hosting.

ID: REQ-static-map-publish-001
Source: [Observed] f1b975a:openspec/specs/static-map-publish/spec.md#Public map export CLI
Scope: v1-mandatory

#### Scenario: Full public export
- **WHEN** an operator runs the public map export CLI without dataset scoping
- **THEN** the command reads the current database-backed application state
- **AND** writes all required public artifacts for heatmap, geodata, and manifest metadata into the target output directory

#### Scenario: Dataset-scoped public export
- **WHEN** an operator runs the public map export CLI with dataset selectors
- **THEN** only the requested artifact groups are regenerated
- **AND** the command preserves the same output contract used by full exports for the selected datasets

### Requirement: Export reads canonical application state
The public map export SHALL treat the application database as the only source of truth for generated artifacts.

ID: REQ-static-map-publish-002
Source: [Observed] f1b975a:openspec/specs/static-map-publish/spec.md#Export reads canonical application state
Scope: v1-mandatory

#### Scenario: Export uses existing ingested data
- **WHEN** the export CLI runs after URA, HDB, or geodata refresh jobs have updated the database
- **THEN** the CLI reads the already-ingested canonical application data from the database
- **AND** it does not fetch upstream source APIs as part of export generation

#### Scenario: Export reflects latest committed data state
- **WHEN** the export CLI completes successfully
- **THEN** the static artifacts reflect the data state present in the database at export time
- **AND** newer upstream data is not visible until a subsequent ingestion and export run occurs

### Requirement: Static artifact manifest contract
The public export SHALL produce a manifest that allows the static frontend to discover artifact versions, paths, and as-of metadata without backend assistance.

ID: REQ-static-map-publish-003
Source: [Observed] f1b975a:openspec/specs/static-map-publish/spec.md#Static artifact manifest contract
Scope: v1-mandatory

#### Scenario: Manifest enumerates published datasets
- **WHEN** a public export completes
- **THEN** it writes a manifest file listing each published dataset group, its relative artifact paths, resolved `as_of` metadata, and any dataset version or fingerprint values needed by the frontend

#### Scenario: Frontend resolves assets from manifest
- **WHEN** the static frontend loads the public manifest
- **THEN** it can locate the current heatmap and geodata artifacts without hardcoding per-file revision names
- **AND** it can surface dataset freshness metadata directly from manifest content

### Requirement: Export output is deterministic and publish-safe
The public export SHALL produce deterministic outputs for the same database state and SHALL avoid leaving a partially published artifact set behind after failures.

ID: REQ-static-map-publish-004
Source: [Observed] f1b975a:openspec/specs/static-map-publish/spec.md#Export output is deterministic and publish-safe
Scope: v1-mandatory

#### Scenario: Deterministic artifact generation
- **WHEN** the export CLI is run multiple times against the same database state and export parameters
- **THEN** the resulting manifest and static artifact contents are byte-stable aside from explicitly versioned metadata fields

#### Scenario: Failed export does not replace previous published set
- **WHEN** the export CLI fails before all required artifacts are generated and validated
- **THEN** the previously published artifact set remains intact
- **AND** no incomplete manifest or partial dataset becomes the active published output
