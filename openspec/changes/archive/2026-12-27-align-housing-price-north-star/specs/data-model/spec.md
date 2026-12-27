## ADDED Requirements

### Requirement: Public Analytical Record Boundary
The data model SHALL treat transaction, canonical-property, geodata, and provenance records as publishable analytical inputs; publication and operational records SHALL remain durable operator control state, while listing, requirement, tag, report, notification, credential, and authenticated-user records stay outside anonymous public state.
ID: REQ-data-model-023
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public evidence is exported
- **WHEN** a dataset is selected for anonymous public publication
- **THEN** its durable inputs are analytical records with traceable provenance rather than live listings or private user state

#### Scenario: Anonymous research state changes
- **WHEN** a visitor changes priorities, comparison context, or saved research
- **THEN** no user, requirement, favorite, tag, or profile record is created or updated in PostgreSQL
