## ADDED Requirements

### Requirement: Conversational Audience Boundary
Listing search, listing detail, alert, requirement, and profile tools SHALL NOT be part of the anonymous public product; any retained conversational workflow SHALL remain private and grounded in durable evidence.
ID: REQ-conversational-ux-002
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor researches housing
- **WHEN** an anonymous visitor uses the public product
- **THEN** price, place, priority, comparison, and provenance journeys are available without chat or listing tools

#### Scenario: Retained private conversation runs
- **WHEN** a private conversational workflow answers a property question
- **THEN** it remains audience-scoped and grounded in persisted facts without becoming a required public delivery surface
