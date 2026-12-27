## ADDED Requirements

### Requirement: Listing Alerts Excluded From Public Product
New-listing, price-drop, deal, cooldown, listing-message, daily-summary, and delivery behavior SHALL remain private when retained and SHALL NOT appear in anonymous public navigation, state, copy, or success criteria.
ID: REQ-proactive-alerts-011
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor uses public research
- **WHEN** the public product renders any journey or explanatory state
- **THEN** it offers no listing alert, notification subscription, deal alert, or portal-monitoring promise

#### Scenario: Retained private alert runs
- **WHEN** a private listing workflow evaluates or delivers an alert
- **THEN** it remains isolated from anonymous public contracts and data dependencies
