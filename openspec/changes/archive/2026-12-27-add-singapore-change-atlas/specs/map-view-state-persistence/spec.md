## ADDED Requirements

### Requirement: Persist Future Context Research State
The anonymous public map SHALL persist the supported Future-context lens, horizon, category/lifecycle/commitment filters, spatial scope, and comparison selections in browser-local versioned research state while excluding fetched Atlas evidence, review data, and private identifiers.

ID: REQ-map-view-state-persistence-011
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Supported Future context state restores
- **WHEN** a visitor returns with valid same-version Future-context state
- **THEN** the lens and supported filters restore before evidence renders
- **AND** evidence is resolved from the active static revision rather than persisted payloads

#### Scenario: Persisted Atlas state is stale or unsupported
- **WHEN** stored state contains an unsupported horizon, filter, capability, or schema version
- **THEN** explicit supported defaults replace invalid fields
- **AND** no server profile or private identifier is consulted

## MODIFIED Requirements

### Requirement: Persist Browser-Local Research State
The anonymous public product SHALL persist only supported Sale/Rent, place/viewport, transaction-filter, heatmap, priority, comparison, overlay, saved-research, display, and Future-context lens/horizon/category/lifecycle/commitment/spatial-scope context in browser-local storage. Listing filters, listing-search state, fetched Atlas evidence, review data, server profiles, and private identifiers SHALL NOT be persisted.

ID: REQ-map-view-state-persistence-013
Source: REQ-housing-price-research-007; openspec/changes/add-expressway-road-overlays/specs/map-view-state-persistence/spec.md#Persist map control state to localStorage; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Supported research context changes
- **WHEN** an anonymous visitor changes supported price, place, comparison, or Future-context research state
- **THEN** the browser stores the versioned state locally after a bounded debounce without a backend write

#### Scenario: Retired listing or prohibited fetched state is encountered
- **WHEN** persisted state contains a listing filter, listing-search field, fetched Atlas payload, review record, or private identifier
- **THEN** that field is rejected or discarded and cannot activate listing, evidence, review, or private behavior
