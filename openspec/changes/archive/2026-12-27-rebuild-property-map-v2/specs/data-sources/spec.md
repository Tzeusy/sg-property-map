## MODIFIED Requirements

### Requirement: Extraction method registry
The system SHALL support seven extraction methods for geodata source payloads: `fixture_json`, `data_gov_sg_api`, `lta_datamall_api`, `shapefile`, `wikipedia_shopping_malls`, `wikipedia_hospitals`, and `basemap_places`.

ID: REQ-data-sources-003
Source: [Observed] f1b975a:openspec/specs/data-sources/spec.md#Extraction method registry
Scope: v1-mandatory

#### Scenario: All extraction methods are dispatchable
- **WHEN** `load_source_payload_async` is called with any of the seven registered extraction methods
- **THEN** the system SHALL dispatch to the corresponding loader implementation
- **AND** SHALL raise `ValueError` for unrecognized extraction methods
