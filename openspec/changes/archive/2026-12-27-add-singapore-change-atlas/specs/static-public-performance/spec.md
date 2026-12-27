## ADDED Requirements

### Requirement: Future Context Interaction and Resource Budgets
The controlled production-build browser harness SHALL include the following Future-context `p75` interaction budgets across `25` valid runs per adopted profile. Values are milliseconds for `LM-4G / MM-4G / HM-5G / DT-WIFI`: first correct Future-context paint after activation with uncached bounded artifacts `3500 / 2600 / 1800 / 1500`; cached horizon change to correct paint `700 / 500 / 350 / 300`; demand-loaded viewport/horizon change `2200 / 1700 / 1200 / 1000`; cached event selection to complete facts `600 / 450 / 300 / 250`; and demand-loaded event selection `2000 / 1500 / 1000 / 900`.

ID: REQ-static-public-performance-007
Source: openspec/changes/define-public-map-performance-budgets/design.md #Decisions; openspec/changes/add-singapore-change-atlas/design.md Decision 11
Scope: v1-mandatory

The existing per-profile peak/retained heap and total browser-storage ceilings SHALL continue to apply to a journey extended with Future-context activation, three horizon changes, two viewport changes, two event-detail opens, one comparison, revision change, degraded fallback, offline revisit, and `30 s` idle.

#### Scenario: Future-context interaction meets its profile budget
- **WHEN** the harness completes a correct cached or demand-loaded Future-context interaction on an adopted profile
- **THEN** `p75` ends only after matching geometry, legend, facts, horizon, provenance, and settled loading state paint within the applicable limit
- **AND** raw samples and causal browser diagnostics are retained

#### Scenario: Extended journey exceeds existing resource ceilings
- **WHEN** the Future-context journey causes peak heap, retained heap, or active-plus-previous-revision storage to exceed `REQ-static-public-performance-004`
- **THEN** the performance gate fails
- **AND** diagnostics attribute Atlas chunks, decoded geometry, map layers, caches, workers, and retained revisions

#### Scenario: Degraded or offline outcome is incorrect
- **WHEN** required Atlas data is unavailable or incompatible in a degraded-fallback or offline-revisit journey
- **THEN** the measured run is valid only if prior verified evidence or an explicit unavailable/degraded state appears without false completeness
- **AND** no live backend request occurs
