## ADDED Requirements

### Requirement: Browser-Local Public Priority Visualization
The public priority visualization SHALL evaluate browser-local weights against published property and place evidence and SHALL NOT require authenticated priority storage, a priorities API, or a server-owned accessibility profile.
ID: REQ-housing-priority-radar-005
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public visitor changes a radar weight
- **WHEN** an anonymous visitor changes a priority weight
- **THEN** visible match context updates from published evidence and the weight remains in that browser

#### Scenario: Evidence is unavailable
- **WHEN** a published dataset cannot evaluate a selected priority
- **THEN** the visualization marks the dimension unavailable instead of requesting a server profile or inventing a score

## REMOVED Requirements

### Requirement: Housing priority profile storage
ID: REQ-housing-priority-radar-001
Source: [Observed] src/main/alembic/versions/20260323_a9c8d7e6f5b4_remove_deprecated_user_priority_columns.py
Scope: v1-mandatory
**Reason**: Server-owned housing-priority persistence was removed and conflicts with anonymous browser-local public priorities.
**Migration**: Public priorities use `REQ-housing-priority-radar-005`; no private persistence replacement is introduced.

### Requirement: Priorities API endpoints
ID: REQ-housing-priority-radar-004
Source: [Observed] openspec/specs/api-layer/spec.md #Deprecated priority endpoints removed
Scope: v1-mandatory
**Reason**: The deprecated priorities endpoints are removed and must not be revived by the adopted public contract.
**Migration**: Public priority evaluation remains browser-local and uses published evidence.
