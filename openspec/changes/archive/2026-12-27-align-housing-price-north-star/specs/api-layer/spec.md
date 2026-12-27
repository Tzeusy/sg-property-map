## ADDED Requirements

### Requirement: Private API Audience Boundary
The API layer SHALL treat listing, requirement, deal, tag, profile, credential, ingestion, and administration routes as private/operator contracts and SHALL NOT make them dependencies of anonymous public research.
ID: REQ-api-layer-045
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous public product loads
- **WHEN** an anonymous visitor uses any public research journey
- **THEN** the journey resolves from published static artifacts without calling private listing, requirement, profile, credential, ingestion, or administration APIs

#### Scenario: Retained private API is operated
- **WHEN** a private/operator client calls an audience-scoped API
- **THEN** that route remains authenticated or operationally scoped and does not become a public product promise
