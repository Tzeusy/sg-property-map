## ADDED Requirements

### Requirement: Orchestration Audience Boundary
Agent orchestration SHALL publish only verified transaction, canonical-property, geodata, provenance, and operational evidence to the anonymous product; listing matching, reports, notifications, and portal workflows SHALL remain private/operator behavior when retained.
ID: REQ-agent-orchestration-021
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public artifacts are produced
- **WHEN** orchestration supplies evidence to public export
- **THEN** the output is derived from durable analytical records and excludes live listing, requirement, alert, and private-user payloads

#### Scenario: Retained private orchestration runs
- **WHEN** listing matching, reporting, or notification orchestration is operated
- **THEN** it remains private and cannot determine anonymous public vocabulary, state, or feature availability
