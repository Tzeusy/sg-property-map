## ADDED Requirements

### Requirement: Listing Actions Excluded From Public Product
The anonymous public product SHALL NOT expose listing favorite, hide, delete, shortlist, ignore, or tag actions; public comparison and saved research SHALL operate on canonical properties in browser-local state.
ID: REQ-listing-actions-004
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public property evidence is shown
- **WHEN** an anonymous visitor inspects a property or comparison
- **THEN** no listing mutation action or server-owned tag state is offered or implied

#### Scenario: Retained private listing action is used
- **WHEN** an authenticated private workflow exposes a listing action
- **THEN** it remains outside anonymous public navigation, state, and success criteria
