## MODIFIED Requirements

### Requirement: Static-public mode is read-only and scope-limited
The `static-public` mode SHALL expose only anonymous Sale/Rent transaction-price research, preference/priority match, place exploration, property comparison, and evidence-explanation workflows supported by published static artifacts.
ID: REQ-static-public-mode-002
Source: doctrine-amendment.md #Before and Adopted Vision Language
Scope: v1-mandatory

#### Scenario: Public research features rendered
- **WHEN** a visitor opens `static-public` mode
- **THEN** the UI renders the read-only map shell and the available Sale/Rent price, PSF, priority-match, place, comparison, and provenance controls
- **AND** unsupported capabilities are absent rather than shown as disabled

#### Scenario: Listing-first and backend-dependent surfaces omitted
- **WHEN** `static-public` mode is active
- **THEN** the UI does not render live listing search or detail, listing actions, portal monitoring, listing-change alerts, marketplace exits, authenticated profile management, ingestion controls, or server-owned requirement management
- **AND** public copy does not describe transaction context as listing mode or inventory

### Requirement: Browser-local saved state
The `static-public` mode SHALL persist theme, Sale/Rent context, priorities, weights, comparison selections, map context, saved research views, and onboarding state in browser-local storage only.
ID: REQ-static-public-mode-004
Source: design.md #Decision 4: Keep personal public context browser-local
Scope: v1-mandatory

#### Scenario: Public research context persists locally
- **WHEN** a visitor changes public research context or saves a view
- **THEN** the state is persisted in browser-local storage and restored on the next visit from the same browser

#### Scenario: Saved state never leaves the browser
- **WHEN** `static-public` mode stores public research state
- **THEN** that state is never sent to backend APIs or associated with a server-side user profile

#### Scenario: Browser storage is unavailable
- **WHEN** browser-local storage is unavailable, denied, or cleared
- **THEN** the public research experience remains usable with defaults and does not silently fall back to server persistence
