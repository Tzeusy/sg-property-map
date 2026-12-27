## ADDED Requirements

### Requirement: Listing Favorites Excluded From Public Product
The anonymous public product SHALL NOT expose a listing favorites dialog or listing favorite/delete actions; the public remember-and-compare need SHALL use browser-local canonical-property comparison and saved research.
ID: REQ-favorites-dialog-005
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor saves research
- **WHEN** an anonymous visitor remembers or compares a property
- **THEN** the selection remains browser-local and no listing favorites dialog or server mutation is offered

#### Scenario: Retained private favorites workflow is operated
- **WHEN** a private authenticated listing workflow includes favorites
- **THEN** it remains outside static-public navigation, copy, state, and success criteria
