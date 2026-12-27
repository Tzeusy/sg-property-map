# Property Map Data Products

## Purpose

Defines the versioned columnar home products, conservative building-footprint matching, self-hosted basemap assets, data-age visibility, location verification, and refresh safety checks.

## Requirements

### Requirement: Versioned home products
The export SHALL publish `home_index`, `home_signals`, `home_trends`, `home_transactions` and `home_footprints` under one immutable revision, with a manifest that names each product's version, size and content hash and the source revision it came from.

ID: REQ-property-map-data-products-001
Source: about/legends-and-lore/rfcs/0003-static-public-publication-contract.md #Publication model; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 3
Scope: v1-mandatory

#### Scenario: One consistent revision
- **WHEN** a visitor uses the application while a new revision is published
- **THEN** all products they see come from one revision until they reload
- **AND** the previous revision's files remain served, so an already open page can still open any home

#### Scenario: Incompatible contract
- **WHEN** the application meets a product version it does not support
- **THEN** it disables the features that need it, explains why, and does not guess at the content

### Requirement: Products agree with their source
Every home SHALL have one readable identifier derived from its name rather than from a database key, and its figures MUST be reproducible from its published transactions.

ID: REQ-property-map-data-products-002
Source: about/heart-and-soul/vision.md rule 1; about/heart-and-soul/vision.md rule 2; about/heart-and-soul/vision.md rule 6
Scope: v1-mandatory

#### Scenario: Database rebuilt
- **WHEN** the database is rebuilt from the same sources with different keys
- **THEN** every home keeps its identifier and shared addresses still open the same home

#### Scenario: Parity check
- **WHEN** verification recalculates every home's figures from its transactions
- **THEN** each sample size matches exactly and each median matches to its published precision

#### Scenario: Transactions without a home
- **WHEN** transactions cannot be linked to a published home
- **THEN** they are counted by reason in the manifest rather than silently dropped

### Requirement: Figures follow stated rules
The export SHALL calculate a home's current figures as the median of its transactions in the 12 months ending at the latest published month of that source, or in 36 months when the 12-month window holds fewer than three, and publish the window and sample size with each figure.

ID: REQ-property-map-data-products-003
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Twelve-month change
- **WHEN** a home has at least three sales in each of the latest two 12-month windows
- **THEN** its change in median price per square foot is published with both sample sizes, and marked when median floor area moved by more than 15%
- **AND** otherwise the change is published as absent

#### Scenario: Private yield
- **WHEN** a private home has at least three sales and three rentals whose median floor areas differ by at most 25%
- **THEN** gross yield is annual median rent per square foot divided by median sale price per square foot
- **AND** it is absent otherwise

#### Scenario: Banded rental areas
- **WHEN** the source gives a rental floor area only as a range
- **THEN** rent per square foot and yield are labelled as estimates

#### Scenario: Remaining lease
- **WHEN** a home's lease start and length are known
- **THEN** remaining lease is calculated from them at the revision date
- **AND** it is never copied from the text of a past transaction

#### Scenario: HDB yield
- **WHEN** an HDB home has at least three sales and three rentals of the same flat type
- **THEN** gross yield is calculated within that flat type
- **AND** it is absent when no flat type has both

#### Scenario: HDB rent per square foot
- **WHEN** the source gives no floor area for HDB rentals
- **THEN** rent per square foot is absent for HDB homes and is not estimated

### Requirement: HDB flat type is preserved
The products SHALL carry HDB flat type for transactions and per-flat-type figures wherever the source provides it.

ID: REQ-property-map-data-products-004
Source: src/main/models/transaction.py; about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Flat type available
- **WHEN** a block has 3-room and 5-room sales
- **THEN** each type has its own median, sample and trend

#### Scenario: Mixed figure
- **WHEN** a block figure combines several flat types
- **THEN** the product marks it as mixed so the application can say so

### Requirement: Buildings are matched conservatively
The export SHALL match a home to a building that contains it or lies within 15 metres, and MUST leave any other home unmatched, except that a private project SHALL also match the other buildings of its site when the map names the site after that project and no other home stands on it, or when a kept list places a further block of that project.

ID: REQ-property-map-data-products-005
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Risks / Trade-offs
Scope: v1-mandatory

#### Scenario: Match quality is visible
- **WHEN** footprints are published
- **THEN** each carries whether the home was inside, nearby or on the same named site, and the manifest reports the matched and unmatched counts

#### Scenario: Site named after another place
- **WHEN** a home stands on a site whose name differs from its own
- **THEN** only the home's own building is matched

#### Scenario: Unknown height
- **WHEN** a building's height is not in the source
- **THEN** it is marked as assumed

### Requirement: The basemap needs no key and no third party
The application SHALL load its basemap, fonts and symbols from its own origin, without credentials, and show the required OpenStreetMap attribution.

ID: REQ-property-map-data-products-006
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 1
Scope: v1-mandatory

#### Scenario: Network audit
- **WHEN** the full scripted journey runs
- **THEN** no map, font or symbol request goes to another origin

#### Scenario: Basemap missing
- **WHEN** the basemap cannot be loaded
- **THEN** homes, stations and labels from the home products still appear on a plain background
- **AND** the application says the basemap is unavailable

#### Scenario: Reproducible basemap
- **WHEN** a revision is published
- **THEN** the manifest records the basemap's source build, extent, size and hash

### Requirement: Age of data is visible
The application SHALL show the latest transaction month on the main screen, and MUST mark sale or rent data as out of date once the date by which the manifest expects newer data has passed.

ID: REQ-property-map-data-products-007
Source: about/heart-and-soul/vision.md #Success Criteria; about/heart-and-soul/architecture.md #6. Fail Safe, Then Explain
Scope: v1-mandatory

#### Scenario: Current data
- **WHEN** data is within its expected period
- **THEN** the screen shows "Sales to <month year>" or "Rentals to <month year>"

#### Scenario: Out-of-date data
- **WHEN** the expected date has passed
- **THEN** the same place shows a caution that names the latest month and links to the affected catalog entry

#### Scenario: Never-initialised source
- **WHEN** a source has no recorded successful fetch
- **THEN** its age is shown as unknown, not as current

### Requirement: Data is refreshed on a schedule
The operator workflow SHALL attempt a refresh from official sources at least monthly within existing source limits, and promote a revision only when contract, parity and size checks pass.

ID: REQ-property-map-data-products-008
Source: about/heart-and-soul/vision.md rule 4; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Why
Scope: v1-mandatory

#### Scenario: Successful refresh
- **WHEN** all checks pass
- **THEN** the new revision becomes active and the previous one remains available for rollback

#### Scenario: Failed refresh
- **WHEN** a source or check fails
- **THEN** the active revision is unchanged and the operator receives the failing step and reason

### Requirement: Locations are verified
The export SHALL check each home's location against other homes in the same postal district or HDB town, and publish it as verified, approximate or failed.

ID: REQ-property-map-data-products-009
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Far from its district
- **WHEN** a home lies more than 3 km from the fifth-nearest other home of its district or town
- **THEN** its location is failed, and it has no footprint, distance or place score

#### Scenario: Shared fallback point
- **WHEN** several HDB blocks have identical coordinates
- **THEN** their locations are approximate and they have no footprint

#### Scenario: Different private projects on one point
- **WHEN** private projects with different names have identical coordinates
- **THEN** none is verified and none has a footprint
- **AND** a project whose district has no confirmed home within 1 km or among the five nearest is failed

#### Scenario: Counts
- **WHEN** a revision is published
- **THEN** the manifest counts verified, approximate and failed locations

### Requirement: Home class follows transaction evidence
The export SHALL derive class from a home's transaction property types, and MUST publish homes that are part landed and part non-landed as mixed instead of defaulting to condominium.

ID: REQ-property-map-data-products-010
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Landed estate
- **WHEN** at least 80% of a private home's transactions are of landed types
- **THEN** its class is landed whatever its catalog label says

#### Scenario: No class and no transactions
- **WHEN** a catalog record has neither a class nor a transaction
- **THEN** it is excluded and counted in the manifest

### Requirement: Transactions belong to the home they name
The export SHALL file each transaction under the block or project named in that transaction, even when the source record groups several, and MUST NOT show a home split from another project's record at that project's location.

ID: REQ-property-map-data-products-011
Source: about/heart-and-soul/vision.md rule 2; about/heart-and-soul/vision.md rule 6; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 14
Scope: v1-mandatory

#### Scenario: Neighbouring blocks in one record
- **WHEN** one source record holds transactions of blocks 995B, 995C and 996B
- **THEN** each block is its own home with only its own transactions
- **AND** a block whose place cannot be confirmed is marked approximate

#### Scenario: Different project in one record
- **WHEN** a private project's transactions sit in another project's record
- **THEN** it becomes its own home, findable by search, with an unverified location

#### Scenario: Spelling variant
- **WHEN** two names differ only by case, spacing, punctuation, or a final S on the same street
- **THEN** they remain one home

### Requirement: Outside map assets are fetched once and recorded
The refresh SHALL fetch the basemap extract only when the newest supported Protomaps build, the area or the zoom differs from the recorded one, and fonts only when their pinned version changes, and MUST record each file's source, build and SHA-256 and build the site only from files that match.

ID: REQ-property-map-data-products-012
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 1; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/proposal.md #Impact
Scope: v1-mandatory

#### Scenario: Nothing new
- **WHEN** the refresh runs and the recorded build is still the newest
- **THEN** it reads the build list and downloads nothing else

#### Scenario: Bad or unavailable extract
- **WHEN** a new extract is unreadable, incomplete or much smaller than the recorded one, or Protomaps cannot be reached
- **THEN** the recorded files stay in use and the refresh says so
- **AND** it fails when nothing usable is recorded, or when a build was asked for by name

#### Scenario: Before publication
- **WHEN** an assembled site is about to be published
- **THEN** its files are checked against their hashes and its figures against its transactions, and a site that fails is not pushed

### Requirement: Parks and supermarkets come from OpenStreetMap
The refresh SHALL take named parks, nature reserves and supermarkets inside Singapore from the recorded basemap extract, credit OpenStreetMap for them, and MUST NOT publish sample rows in place of a real list.

ID: REQ-property-map-data-products-013
Source: about/heart-and-soul/vision.md rule 4
Scope: v1-mandatory

#### Scenario: Neighbouring countries
- **WHEN** the extract holds places in Johor or Batam
- **THEN** they are left out

#### Scenario: A place mapped twice
- **WHEN** two entries share a name within 100 metres
- **THEN** one is kept

### Requirement: A shrunken amenity list is refused
The refresh MUST refuse an amenity list with under half the records of the published one, keep the published one, and report the failure, unless the operator accepts the smaller list.

ID: REQ-property-map-data-products-014
Source: about/heart-and-soul/vision.md rule 4
Scope: v1-mandatory

#### Scenario: Source cut without notice
- **WHEN** a source that listed 461 places lists 105
- **THEN** the 461 stay in use and the refresh fails, naming both numbers

## Source References

- `about/legends-and-lore/rfcs/0003-static-public-publication-contract.md`
- `about/heart-and-soul/vision.md`, `about/heart-and-soul/architecture.md`
