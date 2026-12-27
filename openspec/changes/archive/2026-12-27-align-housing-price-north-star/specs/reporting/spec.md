## ADDED Requirements

### Requirement: Reporting Audience Boundary
Requirement-scoped listing reports, deal highlights, daily summaries, and listing exports SHALL remain private/operator outputs when retained; anonymous public research SHALL explain evidence through price, comparison, and provenance surfaces instead.
ID: REQ-reporting-009
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public visitor requests evidence
- **WHEN** an anonymous visitor inspects a price, match, or comparison
- **THEN** the public surface explains the evidence without generating a listing report, deal summary, or requirement-scoped export

#### Scenario: Retained private report is generated
- **WHEN** a private/operator workflow produces a listing report or summary
- **THEN** the output remains outside anonymous public publication and product positioning
