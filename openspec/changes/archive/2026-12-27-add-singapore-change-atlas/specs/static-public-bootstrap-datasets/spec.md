## ADDED Requirements

### Requirement: Future Context Demand-Loaded Artifact Budgets
Future-context artifacts SHALL remain outside the default price-layer startup path and satisfy the following `p100` encoded byte ceilings: event index `<=128 KiB`, one viewport/category/horizon event chunk `<=512 KiB`, and one planning-parcel chunk `<=1.5 MiB` with an identity ceiling of `<=5 MiB` per chunk.

ID: REQ-static-public-bootstrap-datasets-006
Source: openspec/changes/add-singapore-change-atlas/design.md Decisions 9 and 11
Scope: v1-mandatory

#### Scenario: Default startup does not request Atlas artifacts
- **WHEN** the public map starts in its adopted PSF/default research state
- **THEN** no Future-context index or geometry chunk is required for the first meaningful price layer
- **AND** Atlas bytes do not inflate startup merely to improve later timing

#### Scenario: Atlas artifact exceeds its byte ceiling
- **WHEN** an event index, bounded event chunk, or planning-parcel chunk exceeds its encoded or identity limit
- **THEN** the publication gate fails before activation
- **AND** diagnostics identify revision, dataset, chunk, encoding, identity bytes, and encoded bytes
