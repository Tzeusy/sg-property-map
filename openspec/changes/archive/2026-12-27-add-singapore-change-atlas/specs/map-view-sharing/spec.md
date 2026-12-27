## ADDED Requirements

### Requirement: Share Portable Future Context State
Supported public share/export contracts SHALL encode the Future-context lens, horizon, category/lifecycle/commitment filters, spatial scope, and canonical comparison selections without embedding fetched evidence, private identifiers, or backend state.

ID: REQ-map-view-sharing-012
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Visitor shares Future context
- **WHEN** a visitor exports or links a supported Future-context view
- **THEN** another browser can restore the portable lens and filters against its active compatible static revision
- **AND** the share contains no raw source artifact, review record, user identifier, or server-owned state

#### Scenario: Shared state targets incompatible artifacts
- **WHEN** the receiving client lacks a compatible Atlas capability or state field
- **THEN** it applies explicit defaults and identifies material restoration differences
- **AND** does not call a live backend to fill the gap

## MODIFIED Requirements

### Requirement: Portable Public Research URL
The public share URL SHALL encode only portable research context: canonical Sale/Rent context, map place/viewport, published transaction filters, heatmap metric, overlay visibility, browser-local priority weights, comparison selections, display state, and supported Future-context lens/horizon/category/lifecycle/commitment/spatial-scope fields. It SHALL NOT encode listing filters, listing-search state, fetched Atlas evidence, review data, server profiles, or private identifiers.

ID: REQ-map-view-sharing-015
Source: REQ-housing-price-research-002; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Visitor creates a share URL
- **WHEN** an anonymous visitor activates Share from a supported price, place, comparison, or Future-context view
- **THEN** the URL encodes supported portable research context and omits listing, fetched-evidence, review, and private-user fields
- **AND** the URL is copied or presented for manual copying

#### Scenario: Recipient opens a research URL
- **WHEN** a recipient opens a URL containing supported research parameters
- **THEN** those parameters override corresponding browser-local values before compatible published evidence is rendered
- **AND** no backend profile or private API is requested

#### Scenario: URL contains retired or unsupported fields
- **WHEN** a shared URL contains a retired listing-search, fetched-evidence, review, or unsupported Future-context parameter
- **THEN** the parameter is rejected or ignored without activating prohibited behavior

### Requirement: Public Research State Export and Import
The public product SHALL export and import a versioned JSON research-state document containing only supported Sale/Rent, place, transaction-filter, priority, comparison, overlay, display, and Future-context lens/horizon/category/lifecycle/commitment/spatial-scope context.

ID: REQ-map-view-sharing-016
Source: REQ-housing-price-research-007; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Visitor exports research state
- **WHEN** an anonymous visitor activates Export
- **THEN** a versioned JSON file is downloaded with supported portable research context and no listing, fetched-evidence, review, or private-user state

#### Scenario: Visitor imports valid research state
- **WHEN** an anonymous visitor imports a compatible research-state document
- **THEN** validated fields are restored locally and public research surfaces update against the active static revision without backend writes

#### Scenario: Visitor imports invalid research state
- **WHEN** an imported document is malformed, unsupported, or contains prohibited state
- **THEN** the current research state remains unchanged and an actionable error is shown
