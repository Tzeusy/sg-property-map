## ADDED Requirements

### Requirement: Anonymous Housing-Research UI Boundary
The public web UI SHALL use Sale/Rent transaction context and SHALL expose price research, place exploration, priority match, property comparison, and provenance without listing browsers, listing detail, shortlist/ignore actions, marketplace exits, authenticated profiles, or operator controls.
ID: REQ-web-ui-032
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous public UI renders
- **WHEN** the web UI runs in anonymous public mode
- **THEN** its navigation, controls, results, and copy use the housing-research contract and omit listing-first or backend-dependent surfaces

#### Scenario: Full private UI renders
- **WHEN** the web UI runs as an authenticated private/operator application
- **THEN** retained private surfaces remain separated from anonymous public navigation, state, and product claims
