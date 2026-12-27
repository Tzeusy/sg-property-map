# Static Public Publication Store

## Purpose

Defines revisioned storage, activation, rollback, integrity, and retention behavior for static-public publication artifacts.

## Requirements

### Requirement: Revisioned static publication sets
The export system SHALL publish static-public artifacts as immutable revisioned sets with explicit active revision selection.

ID: REQ-static-public-publication-store-001
Source: [Observed] f1b975a:openspec/specs/static-public-publication-store/spec.md#Revisioned static publication sets
Scope: v1-mandatory

#### Scenario: New revision is staged before activation
- **WHEN** a publication run generates artifacts
- **THEN** artifacts MUST be written to a non-active staged revision
- **AND** activation MUST occur only after revision integrity checks pass

#### Scenario: Failed publication preserves previous active revision
- **WHEN** validation or promotion fails during publication
- **THEN** the currently active revision MUST remain unchanged
- **AND** the failed revision MUST NOT be marked active

### Requirement: Atomic promotion and rollback safety
The publication workflow SHALL support atomic active-revision promotion and deterministic rollback to the previous known-good revision.

ID: REQ-static-public-publication-store-002
Source: [Observed] f1b975a:openspec/specs/static-public-publication-store/spec.md#Atomic promotion and rollback safety
Scope: v1-mandatory

#### Scenario: Atomic promotion switches active revision once
- **WHEN** a staged revision passes validation
- **THEN** the active revision reference MUST switch atomically in a single promotion step
- **AND** clients MUST observe either the old or new revision, never a mixed state

#### Scenario: Rollback restores prior revision contract
- **WHEN** operators trigger rollback after a bad publication
- **THEN** the active revision MUST revert to the previous known-good revision
- **AND** manifest and dataset pointers MUST resolve consistently to that reverted revision

### Requirement: Revision integrity and retention policy
The publication system SHALL verify revision integrity and enforce bounded retention of historical revisions.

ID: REQ-static-public-publication-store-003
Source: [Observed] f1b975a:openspec/specs/static-public-publication-store/spec.md#Revision integrity and retention policy
Scope: v1-mandatory

#### Scenario: Integrity checks validate referenced artifacts
- **WHEN** a revision is validated pre-activation
- **THEN** every manifest dataset entry MUST resolve to an existing artifact with matching integrity metadata
- **AND** activation MUST fail if any referenced artifact is missing or mismatched

#### Scenario: Retention policy prunes old revisions safely
- **WHEN** retained revision count exceeds configured retention limits
- **THEN** only non-active, non-protected revisions MAY be pruned
- **AND** active revision and rollback target revisions MUST remain available
