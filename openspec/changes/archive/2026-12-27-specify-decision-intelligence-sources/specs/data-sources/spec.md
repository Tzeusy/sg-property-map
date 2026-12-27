## ADDED Requirements

### Requirement: Effective-dated decision-intelligence source governance
The system SHALL govern official market-index, pipeline, policy-rule, and static-network inputs through the signed decision-intelligence registry in addition to existing transaction and geodata source configuration.

ID: REQ-data-sources-013
Source: about/legends-and-lore/rfcs/0002-data-collection-and-normalization.md#Source-safe ingestion
Scope: v1-mandatory

#### Scenario: Registered source release is normalized
- **WHEN** a dependent ingestion processes an admitted source release
- **THEN** it preserves registry revision, source release, fetched-at, content hash, schema revision, row count, effective period, segment/geography keys, and fallback use
- **AND** later source revisions do not overwrite prior normalized history

#### Scenario: Source schema drifts
- **WHEN** required fields, types, segment vocabulary, or period semantics differ from the admitted schema revision
- **THEN** the new release is quarantined as schema drift
- **AND** the last verified release remains available only with stale/degraded freshness

### Requirement: Rejected source decisions remain enforceable
The system SHALL preserve rejected candidate records and SHALL prevent them from becoming production dependencies without a new signed registry revision.

ID: REQ-data-sources-014
Source: openspec/changes/specify-decision-intelligence-sources/design.md#Decision 1: Use one explicit admission registry with accepted and rejected records
Scope: v1-mandatory

#### Scenario: Rejected source is proposed by an implementation
- **WHEN** implementation references paid REALIS, live Bus Arrival, live OneMap routing as authoritative truth, or commercial bank marketing rates
- **THEN** validation rejects the source dependency
- **AND** reports the registered fallback and rejection rationale
