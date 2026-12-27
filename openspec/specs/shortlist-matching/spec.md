# Shortlist Matching

## Purpose

Defines how the system resolves listing project names to canonical developments, matches listings against per-requirement target development lists, filters by per-requirement constraints (budget, bedrooms, study, property type), normalizes project names, generates fingerprints, and performs two-tier deduplication.

## Requirements

### Requirement: Canonical name resolution
The system SHALL maintain a registry of target developments with canonical names, aliases, addresses, coordinates, and district numbers for matching against listing project names.

ID: REQ-shortlist-matching-011
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Canonical name resolution
Scope: v1-mandatory

#### Scenario: Listing matches canonical name
- **WHEN** a listing's project name exactly matches a canonical development name (e.g., "Marina One")
- **THEN** the listing is tagged with the canonical development identifier

#### Scenario: Listing matches alias
- **WHEN** a listing's project name matches a known alias (e.g., "Marina One Residences" for "Marina One")
- **THEN** the listing is tagged with the canonical development identifier

#### Scenario: Fuzzy match on project name
- **WHEN** a listing's project name does not exactly match any canonical name or alias but is a close fuzzy match
- **THEN** the system applies fuzzy matching with a configurable similarity threshold (default: 85% via rapidfuzz)
- **AND** tags the listing if the match confidence exceeds the threshold

#### Scenario: Development registry includes coordinates
- **WHEN** a canonical development record includes lat/lon coordinates
- **THEN** those coordinates are available for geocoding enrichment of listings for that development

#### Scenario: Development registry includes district
- **WHEN** a canonical development record includes a district field
- **THEN** the district number is available for portal-specific searches (e.g., EdgeProp uses district for area-based search URLs)

### Requirement: Project name normalization
The system SHALL normalize listing project names before comparison to improve matching accuracy.

ID: REQ-shortlist-matching-012
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Project name normalization
Scope: v1-mandatory

#### Scenario: Project name lowercased and trimmed
- **WHEN** a project name is normalized
- **THEN** the name is lowercased and leading/trailing whitespace is stripped

#### Scenario: Common suffixes removed
- **WHEN** a project name contains common suffixes
- **THEN** the following suffixes are removed: "residences", "residence", "condo", "condominium", "condominiums", "suites", "tower", "towers"

#### Scenario: Abbreviations standardized
- **WHEN** a project name contains common abbreviations
- **THEN** they are expanded to full forms: "blk" to "block", "blvd" to "boulevard", "dr" to "drive", "rd" to "road", "st" to "street", "ave" to "avenue", "cres" to "crescent", "cl" to "close", "terr" to "terrace"

#### Scenario: Multiple spaces collapsed
- **WHEN** normalization produces multiple consecutive spaces
- **THEN** they are collapsed into a single space

### Requirement: Fingerprint generation
The system SHALL generate deterministic fingerprints for cross-source listing deduplication.

ID: REQ-shortlist-matching-013
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Fingerprint generation
Scope: v1-mandatory

#### Scenario: Fingerprint computed from key attributes
- **WHEN** a listing fingerprint is generated
- **THEN** it is computed as a SHA-256 hash of the pipe-delimited normalized values: `normalized_project | normalized_address | size_sqft (2 decimals) | bedrooms | property_type`
- **AND** the result is truncated to the first 16 hex characters for readability

#### Scenario: Fingerprint normalization
- **WHEN** listing attributes are prepared for fingerprinting
- **THEN** project is passed through `normalize_project_name`, address is lowercased and stripped, size_sqft is formatted to 2 decimal places, and property_type is lowercased and stripped
- **AND** missing optional fields (address, size_sqft, bedrooms) use empty strings

### Requirement: Two-tier deduplication
The system SHALL use a two-tier deduplication strategy combining exact fingerprint matching and fuzzy matching.

ID: REQ-shortlist-matching-014
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Two-tier deduplication
Scope: v1-mandatory

#### Scenario: Tier 1 fingerprint exact match
- **WHEN** a listing's fingerprint matches an existing listing in the database or within the current batch
- **THEN** the listing is classified as a duplicate
- **AND** the duplicate is excluded from further processing

#### Scenario: Tier 2 fuzzy match
- **WHEN** no fingerprint match is found
- **THEN** the system searches for fuzzy duplicates using rapidfuzz string similarity (threshold >= 85%) on normalized project names and addresses
- **AND** applies a 5% size tolerance when both listings have size_sqft values
- **AND** only compares listings with the same property_type

#### Scenario: Fuzzy address comparison uses token set ratio
- **WHEN** both listings have addresses during fuzzy comparison
- **THEN** the system uses `fuzz.token_set_ratio` for address comparison (tolerates extra tokens like unit numbers)
- **AND** the address similarity must also meet the 85% threshold

### Requirement: Batch matching
The system SHALL support efficient batch matching of multiple project names against the development registry.

ID: REQ-shortlist-matching-015
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Batch matching
Scope: v1-mandatory

#### Scenario: Batch matching via match_listings_batch
- **WHEN** `match_listings_batch` is called with a list of project names
- **THEN** the registry is loaded once and each project name is matched against it
- **AND** the function returns a dict mapping `{original_name: canonical_name_or_none}` for every input name

### Requirement: Registry seeds canonical property catalog
The shortlist registry entries SHALL be available to seed canonical property rows and aliases.

ID: REQ-shortlist-matching-016
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Registry seeds canonical property catalog
Scope: v1-mandatory

#### Scenario: Registry seeds canonical property catalog
- **WHEN** shortlist registry entries are loaded
- **THEN** they are available to seed canonical property rows and aliases
- **AND** registry coordinates and districts are treated as high-confidence inputs to canonical property resolution

#### Scenario: Listing or transaction matches canonical property alias
- **WHEN** a listing or URA transaction project name matches a stored canonical property alias
- **THEN** the resolver attaches the row to that canonical property ID
- **AND** does not require read-time project-name inference to recover identity

#### Scenario: Ambiguous fuzzy match remains unresolved
- **WHEN** fuzzy matching does not meet the configured confidence bar or would merge multiple plausible properties
- **THEN** the system leaves the row attached to an unresolved or newly inferred canonical property instead of auto-merging it into an uncertain match

### Requirement: Shared property resolution workflow
The system SHALL use one canonical property resolution workflow across registry seeding, listing ingest, transaction ingest, and historical backfills.

ID: REQ-shortlist-matching-017
Source: [Observed] f1b975a:openspec/specs/shortlist-matching/spec.md#Shared property resolution workflow
Scope: v1-mandatory

#### Scenario: Shared resolution order
- **WHEN** the resolver attempts to attach a project name to a canonical property
- **THEN** it checks normalized alias matches, canonical-name matches, shortlist-registry hints, and high-confidence fuzzy matches in a deterministic order

#### Scenario: New inferred property created
- **WHEN** no safe match exists for an incoming project name
- **THEN** the system creates a new canonical property in an inferred or unresolved state
- **AND** persists the observed name as an alias or provisional canonical name

### Requirement: Canonical Resolution Without Public Shortlist Semantics
Canonical naming, fingerprinting, deduplication, catalog seeding, and property resolution MAY support public evidence, but requirement-driven shortlist matching and listing constraints SHALL remain private when retained and SHALL NOT define public comparison.

ID: REQ-shortlist-matching-010
Source: openspec/changes/archive/2026-12-27-align-housing-price-north-star/design.md #Capability Disposition
Scope: v1-mandatory

#### Scenario: Public property identity is resolved
- **WHEN** a public transaction or comparison references a property
- **THEN** canonical identity may be used without exposing shortlist, requirement, or listing-match semantics

#### Scenario: Retained private matching runs
- **WHEN** a private workflow filters listings against a requirement
- **THEN** the result remains outside anonymous public state, copy, and feature availability
