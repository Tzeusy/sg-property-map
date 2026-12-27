## ADDED Requirements

### Requirement: Telegram Is a Private Delivery Surface
Telegram polling, credentials, commands, listing queries, deals, requirements, proactive alerts, and summaries SHALL remain private/operator capabilities when retained and SHALL NOT be required by the anonymous public product.
ID: REQ-telegram-bot-012
Source: openspec/changes/align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Anonymous visitor researches housing
- **WHEN** an anonymous visitor uses price, place, priority, comparison, or provenance journeys
- **THEN** no Telegram account, bot credential, command, or delivery path is required or advertised

#### Scenario: Retained private bot is operated
- **WHEN** a private/operator Telegram workflow runs
- **THEN** it remains audience-scoped and cannot define public product vocabulary or success criteria
