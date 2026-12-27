# Property Map Responsiveness

## Purpose

Defines client responsiveness budgets, smooth panning frame limits, cold-load usefulness targets, compressed download caps, deterministic work-count limits, and reproducible browser benchmark requirements.

## Requirements

### Requirement: Local actions respond immediately
Actions answered from data already loaded SHALL show their result within 100 ms at the 75th percentile on the desktop and mid-tier phone profiles.

ID: REQ-property-map-responsiveness-001
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Context; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why
Scope: v1-mandatory

#### Scenario: Change measure, context, filter, year or weight
- **WHEN** the visitor makes one of these changes
- **THEN** the panel and map show the matching result within the budget

#### Scenario: Continuous control
- **WHEN** the visitor drags a range, year or weight
- **THEN** intermediate results follow the pointer and only the latest position is ever left on screen

#### Scenario: Open a home
- **WHEN** the visitor selects a home
- **THEN** its headline evidence appears within the budget, before its transactions finish loading

### Requirement: Map movement stays smooth
Panning and zooming with every home shown SHALL keep the 95th-percentile frame at or below 20 ms on the desktop profile and 34 ms on the mid-tier phone profile.

ID: REQ-property-map-responsiveness-002
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Spike evidence
Scope: v1-mandatory

#### Scenario: Owner's slow case
- **WHEN** "Every home" is on, the whole island is shown, and the scripted journey pans the map
- **THEN** frame times meet the budget

### Requirement: The first visit is useful quickly
On a cold visit the application SHALL show ranked homes with prices, then a coloured map, within these 75th-percentile limits: desktop profile 1.0 s and 2.5 s; mid-tier phone profile 2.5 s and 5.0 s.

ID: REQ-property-map-responsiveness-003
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 4
Scope: v1-mandatory

#### Scenario: List before map
- **WHEN** the map engine is slower than the home data
- **THEN** the visitor can search, rank and open homes while the map is still loading
- **AND** nothing already on screen shifts when the map appears

#### Scenario: Return visit
- **WHEN** a visitor returns while the same data revision is active
- **THEN** the coloured map appears within 1.5 s on the desktop profile and 2.5 s on the mid-tier phone profile

### Requirement: Downloads stay within fixed limits
The published application SHALL keep compressed transfer within: shell 100 KiB; map engine 450 KiB; startup home data 400 KiB; everything up to the first coloured map 1.25 MiB; any single home's transactions 64 KiB.

ID: REQ-property-map-responsiveness-004
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Spike evidence
Scope: v1-mandatory

#### Scenario: Limit exceeded
- **WHEN** a build or data revision exceeds a limit
- **THEN** its gate fails and names the item, its size and its limit

#### Scenario: Unopened features cost nothing
- **WHEN** a visitor has not opened the catalog, comparison or street view
- **THEN** no data or code used only by them has been requested before the first coloured map

### Requirement: Work per action is bounded
The application SHALL limit work by count: one map data update per rendered frame at most; no request for a change answerable from loaded data; at most one transaction request per home opened; and page elements that do not grow with the number of homes.

ID: REQ-property-map-responsiveness-005
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Counted, not timed
- **WHEN** the gate replays a scripted journey on the synthetic city
- **THEN** reported work counts equal or fall below their limits regardless of machine speed

#### Scenario: Superseded work is dropped
- **WHEN** a newer action replaces one still in progress
- **THEN** the older result is never displayed

### Requirement: Timing evidence is reproducible
Timing budgets SHALL be judged only by the browser benchmark on the production build, using hardware-drawn graphics, named profiles and at least 25 runs, and MUST NOT decide the landing gate.

ID: REQ-property-map-responsiveness-006
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 6
Scope: v1-mandatory

#### Scenario: Software rendering detected
- **WHEN** the benchmark finds that graphics are drawn in software
- **THEN** it refuses to report frame times as evidence and says why

#### Scenario: Profiles
- **WHEN** a benchmark is reported
- **THEN** it names the profile: desktop is 1440x900, unthrottled CPU, 30 Mbps and 20 ms delay; mid-tier phone is 390x844 at 3x density, 4x CPU slowdown, 4 Mbps and 75 ms delay
- **AND** it includes the revision, commit, graphics renderer and raw samples

#### Scenario: Phone limits are provisional
- **WHEN** phone results come only from the throttled desktop profile
- **THEN** the report says no real phone was measured

## Source References

- `openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md`
- `about/heart-and-soul/v1.md`
