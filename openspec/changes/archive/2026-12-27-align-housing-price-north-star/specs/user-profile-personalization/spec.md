## ADDED Requirements

### Requirement: Public Personalization Boundary
Authenticated secrets, landmarks, profiles, and any retained server-owned priorities SHALL remain private; the anonymous public product SHALL NOT require or write a server profile for priorities, comparison, place context, or saved research.
ID: REQ-user-profile-personalization-005
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor personalizes research
- **WHEN** an anonymous visitor changes public research context
- **THEN** the state remains browser-local and no profile workspace or personalization API is required

#### Scenario: Retained private profile is used
- **WHEN** an authenticated user opens a private profile workspace
- **THEN** that capability remains outside anonymous public navigation and product claims

## MODIFIED Requirements

### Requirement: Profile workspace integration
The private frontend SHALL provide a profile workspace for secrets and landmarks and SHALL NOT restore server-owned housing-priority persistence or priority-profile controls.
ID: REQ-user-profile-personalization-004
Source: [Observed] frontend/src/components/ProfilePanelContent.tsx
Scope: v1-mandatory

#### Scenario: Private profile workspace opens
- **WHEN** an authenticated user opens the profile workspace
- **THEN** the workspace presents the observed Secrets and Landmarks sections without housing-priority persistence controls

#### Scenario: Anonymous public product renders
- **WHEN** the frontend runs in anonymous public mode
- **THEN** the profile workspace is absent and public priorities remain browser-local

## REMOVED Requirements

### Requirement: Housing priorities profile axis
ID: REQ-user-profile-personalization-003
Source: [Observed] src/main/alembic/versions/20260323_a9c8d7e6f5b4_remove_deprecated_user_priority_columns.py
Scope: v1-mandatory
**Reason**: Server-owned housing-priority persistence and endpoints were removed; retaining this requirement would revive stale behavior.
**Migration**: Anonymous priorities use browser-local state and published evidence; no private persistence replacement is introduced.
