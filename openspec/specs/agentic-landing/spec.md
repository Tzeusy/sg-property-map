# Agentic Landing

## Purpose

Defines the offline hermetic gate, anti-false-green test integrity rules, scoped direct-landing command, and publication-separation invariants for the property map application.

## Requirements

### Requirement: One gate judges the exact commit
The gate SHALL judge a commit's own files in a clean, offline environment without a database, Docker or credentials, and cover types, lint, tests, contracts, dependency direction, requirement tracing, size limits, work counts and synthetic-city journeys.

ID: REQ-agentic-landing-001
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 8; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #13. Acceptance and review gate
Scope: v1-mandatory

#### Scenario: Uncommitted files cannot help
- **WHEN** a commit passes only because of an uncommitted or untracked file
- **THEN** the gate fails

#### Scenario: Missing prerequisite
- **WHEN** a pinned tool, browser or dependency is missing
- **THEN** the gate fails, names it, and does not download it

#### Scenario: Truncated run
- **WHEN** a test run ends without its completion record or runs no tests
- **THEN** the gate fails

### Requirement: Failures cannot be hidden
The gate SHALL fail when a test is skipped, disabled, focused, retried to success or never executed, and when a requirement recorded as delivered has no citing test.

ID: REQ-agentic-landing-002
Source: about/craft-and-care/testing-and-verification.md #Testing and Verification; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Skipped test
- **WHEN** a commit marks a test as skipped
- **THEN** the gate fails and names the test

#### Scenario: Same tree, different result
- **WHEN** a tree that failed the gate later passes with identical inputs
- **THEN** the gate reports it as flaky and does not pass

#### Scenario: Cutover
- **WHEN** the public address is about to change over
- **THEN** every mandatory requirement is recorded as delivered or has named non-gate evidence

### Requirement: One command lands work in scope
Once the owner enables direct landing, the landing command SHALL accept only changes confined to the property map application and its home-product modules, hold a clone-wide lock, integrate them with the latest landing branch, gate the resulting commit, and push exactly that commit.

ID: REQ-agentic-landing-003
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Landing branch moved
- **WHEN** another change lands while the gate is running
- **THEN** the command integrates and gates again, at most five times, before stopping

#### Scenario: Out-of-scope file
- **WHEN** a change touches anything outside the declared scope, including specifications, size limits, shared export code, the gate or the landing command
- **THEN** the command refuses and directs it to the RFC 0005 review route

#### Scenario: Failure leaves work intact
- **WHEN** integration, the gate or the push fails
- **THEN** the author's branch and commits are unchanged

#### Scenario: Not enabled
- **WHEN** the owner has not enabled direct landing
- **THEN** the command gates the change, pushes nothing and names the review route

### Requirement: Landing never publishes
Landing SHALL NOT change the public site, and publication MUST run its own verification of the exact built artifact.

ID: REQ-agentic-landing-004
Source: about/legends-and-lore/rfcs/0003-static-public-publication-contract.md #Verification model; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 8
Scope: v1-mandatory

#### Scenario: Land without release
- **WHEN** a change lands
- **THEN** the public site serves the same revision as before

#### Scenario: Verify after release
- **WHEN** a revision is published
- **THEN** the mandatory journeys run against the public address, and a failure is reported with the rollback command

## Source References

- `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md`
- `about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md`
