## ADDED Requirements

### Requirement: Optional Future Context Public Workflow
When compatible Atlas artifacts are published, `static-public` mode SHALL expose Future context as an anonymous factual research workflow and SHALL omit it otherwise without using a private or live API fallback.

ID: REQ-static-public-mode-005
Source: openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Verified Atlas capability is supported
- **WHEN** the active static manifest declares compatible Future-context artifacts supported
- **THEN** the anonymous public map exposes the lens, horizons, location facts, comparison, and point-of-use provenance
- **AND** all evidence is loaded from the active static revision

#### Scenario: Atlas capability is unsupported or incompatible
- **WHEN** the active manifest omits the capability or declares it unsupported, malformed, or newer than the client supports
- **THEN** the public UI omits Future context
- **AND** does not call a private/live backend or present an empty state as complete coverage

## MODIFIED Requirements

### Requirement: Static-public mode is read-only and scope-limited
The `static-public` mode SHALL expose only anonymous Sale/Rent transaction-price research, preference/priority match, place exploration, property comparison, evidence explanation, and capability-supported Future-context planning evidence workflows backed by published static artifacts.

ID: REQ-static-public-mode-009
Source: openspec/changes/align-housing-price-north-star/doctrine-amendment.md #Before and Adopted Vision Language; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Public research features rendered
- **WHEN** a visitor opens `static-public` mode
- **THEN** the UI renders the read-only map shell and available Sale/Rent price, PSF, priority-match, place, comparison, provenance, and capability-supported Future-context controls
- **AND** unsupported capabilities are absent rather than shown as disabled

#### Scenario: Listing-first and backend-dependent surfaces omitted
- **WHEN** `static-public` mode is active
- **THEN** the UI does not render live listing search or detail, listing actions, portal monitoring, listing-change alerts, marketplace exits, authenticated profile management, ingestion controls, or server-owned requirement management
- **AND** public copy does not describe transaction context as listing mode or inventory

### Requirement: Browser-local saved state
The `static-public` mode SHALL persist theme, Sale/Rent context, priorities, weights, comparison selections, map context, saved research views, onboarding state, and supported Future-context lens/horizon/filter state in browser-local storage only.

ID: REQ-static-public-mode-010
Source: openspec/changes/align-housing-price-north-star/design.md Decision 4; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

#### Scenario: Public research context persists locally
- **WHEN** a visitor changes supported public research or Future-context settings or saves a view
- **THEN** the state is persisted in browser-local storage and restored on the next visit from the same browser

#### Scenario: Saved state never leaves the browser
- **WHEN** `static-public` mode stores public research state
- **THEN** that state is never sent to backend APIs or associated with a server-side user profile

#### Scenario: Browser storage is unavailable
- **WHEN** browser-local storage is unavailable, denied, or cleared
- **THEN** the public research experience remains usable with defaults and does not silently fall back to server persistence
