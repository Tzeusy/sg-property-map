## ADDED Requirements

### Requirement: Landmark Audience Boundary
Authenticated landmark CRUD, geocoding, and listing-distance context SHALL remain private when retained; anonymous public place and accessibility research SHALL use browser-local priorities and published evidence.
ID: REQ-user-landmarks-004
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public visitor evaluates a place
- **WHEN** an anonymous visitor explores place or accessibility context
- **THEN** the journey uses published evidence without creating or querying a user landmark record

#### Scenario: Retained private landmark is used
- **WHEN** an authenticated private workflow uses a landmark
- **THEN** it remains outside anonymous public state and feature availability
