## ADDED Requirements

### Requirement: Anonymous Public Shell Boundary
The app shell SHALL make housing-price research the anonymous public entry and SHALL keep authenticated listing, administration, and operator routes outside that public navigation contract.
ID: REQ-app-shell-005
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor opens the shell
- **WHEN** the app shell runs for an anonymous public visitor
- **THEN** navigation exposes price, place, priority, comparison, and provenance journeys without listing detail, profile, ingestion, or administration routes

#### Scenario: Retained private shell is operated
- **WHEN** an authenticated private/operator shell is available
- **THEN** its routes remain explicitly outside the anonymous public navigation and success criteria
