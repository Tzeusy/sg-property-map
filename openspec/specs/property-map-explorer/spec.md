# Property Map Explorer

## Purpose

Defines the interactive Singapore property map explorer covering multi-scale rendering, Sale and Rent contexts, measures, interactive histograms, filtering, ranking, home panels, priorities, comparison, URL state, accessibility, and privacy.

## Requirements

### Requirement: Homes are drawn at the detail the zoom supports
The map SHALL show area summaries at island scale, individual homes at town scale, and building shapes at street scale, coloured by the same chosen measure throughout, and SHALL let the visitor show every home at any zoom.

ID: REQ-property-map-explorer-001
Source: about/heart-and-soul/v1.md #V1 Ships; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 2
Scope: v1-mandatory

#### Scenario: Island view
- **WHEN** the visitor views the whole island
- **THEN** areas show the median of the chosen measure for the homes inside them
- **AND** each area can report how many homes it summarises, how many are HDB and private, and whether it holds fewer than three, by pointer, touch or keyboard

#### Scenario: Every home at once
- **WHEN** the visitor turns on "Every home" at island scale
- **THEN** each home matching the filters is drawn individually

#### Scenario: Street view
- **WHEN** the visitor zooms to street scale
- **THEN** homes with a matched footprint appear as coloured buildings labelled with their value
- **AND** homes without a match remain visible as points
- **AND** when the background map is present, the buildings around them stand in 3D in one neutral colour

#### Scenario: A project of several blocks
- **WHEN** a private project has several matched blocks or a tower on a podium
- **THEN** all of them are drawn in that project's colour, each at its own height

#### Scenario: No value for a home
- **WHEN** a home has no evidence for the chosen measure
- **THEN** it is drawn in the neutral "no data" colour and is never given a value colour

### Requirement: Sale and rent evidence are separate contexts
The application SHALL present either Sale or Rent evidence at a time and MUST NOT mix the two in one measure, except in gross yield, which states both inputs.

ID: REQ-property-map-explorer-002
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Switch context
- **WHEN** the visitor switches from Sale to Rent
- **THEN** the map, histogram, list and open home panel all change to rent evidence together
- **AND** location, home-type filters and selection are preserved

### Requirement: The visitor chooses what colour means
The application SHALL offer these measures: price per square foot, typical price, 12-month change, gross yield, distance to the nearest station, and personal match in Sale; and monthly rent, rent per square foot, gross yield, distance to the nearest station, and personal match in Rent.

ID: REQ-property-map-explorer-003
Source: about/heart-and-soul/v1.md #V1 Ships; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 9
Scope: v1-mandatory

#### Scenario: Change measure
- **WHEN** the visitor picks another measure
- **THEN** the map, histogram and ranking update to it and name it with its unit

#### Scenario: Measure defined on request
- **WHEN** the visitor asks what a measure means
- **THEN** the application states how it is calculated, its period and its limits

### Requirement: The histogram is legend, summary and filter
The application SHALL show a histogram of the homes in view, coloured with the map's own scale, in which selecting a range limits the map and list to that range until it is cleared.

ID: REQ-property-map-explorer-004
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Experience
Scope: v1-mandatory

#### Scenario: Follow the map
- **WHEN** the visitor moves the map
- **THEN** the histogram, home count and median describe the homes now in view

#### Scenario: Select a range
- **WHEN** the visitor selects a range by pointer, touch or keyboard
- **THEN** only homes within the range keep their colour and appear in the list
- **AND** the range persists as a removable filter when the measure changes

#### Scenario: Values beyond the scale
- **WHEN** homes fall outside the histogram's displayed ends
- **THEN** the end is labelled as "or less" or "or more" and those homes are counted there

### Requirement: Homes can be filtered by type and evidence
The application SHALL filter homes by class, one HDB flat type, typical price, monthly rent, typical floor area, straight-line distance to a station, remaining lease and minimum number of transactions. Filters combine, persist across measure changes and appear as removable chips.

ID: REQ-property-map-explorer-005
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Budget near a station
- **WHEN** the visitor sets a maximum price and a maximum station distance, then changes the measure
- **THEN** only homes meeting both limits remain, coloured by the new measure

#### Scenario: Flat types not published
- **WHEN** the active revision has no flat-type product
- **THEN** the flat-type filter is absent and the catalog explains that block figures mix flat types

#### Scenario: Flat type narrows the evidence
- **WHEN** the visitor selects 4-room flats
- **THEN** HDB prices, rents, samples and trends are calculated from 4-room transactions only
- **AND** non-HDB homes are excluded while the flat-type filter is active

#### Scenario: Nothing matches
- **WHEN** the filters exclude every home in view
- **THEN** the application says so and offers to clear the filters or show the nearest matching homes

### Requirement: Homes in view are ranked
The application SHALL list the homes in view ordered by the chosen measure, and MUST rank homes with fewer than three transactions after homes with enough evidence.

ID: REQ-property-map-explorer-006
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Thin evidence does not top the list
- **WHEN** a home's value rests on one or two transactions
- **THEN** it appears after adequately sampled homes and is marked "few sales" or "few rentals"

#### Scenario: Direction
- **WHEN** a measure is first chosen
- **THEN** price, rent and distance list the lowest first, other measures the highest first, and the visible direction control reverses it

#### Scenario: List and map agree
- **WHEN** the visitor points at or focuses a list entry
- **THEN** the same home is highlighted on the map

### Requirement: A home panel shows price evidence
Selecting a home SHALL open a panel with its headline measure, period, sample size, yearly trend, individual transactions, tenure and remaining lease where known.

ID: REQ-property-map-explorer-007
Source: about/heart-and-soul/vision.md rule 2; about/heart-and-soul/v1.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Headline states its basis
- **WHEN** a home panel opens
- **THEN** the headline figure shows the period it covers and how many transactions it summarises

#### Scenario: Older evidence is labelled
- **WHEN** a home has fewer than three transactions in the latest 12 months but has some in the latest 36
- **THEN** the panel uses the 36-month figure and labels that longer period

#### Scenario: No evidence
- **WHEN** a home has no transaction in the latest 36 months
- **THEN** the panel says so, shows any older transactions with their dates, and gives no current price

#### Scenario: Transactions cannot be loaded
- **WHEN** the transaction request fails
- **THEN** the headline and trend remain, and the panel explains the failure and offers a retry

### Requirement: A home panel shows place signals
The home panel SHALL show the nearest station and its straight-line distance, primary schools within 1 km and between 1 and 2 km, and scored amenities.

ID: REQ-property-map-explorer-008
Source: about/heart-and-soul/v1.md #V1 Ships
Scope: v1-mandatory

#### Scenario: Distance is not overstated
- **WHEN** a distance is shown
- **THEN** it is labelled as straight-line and is not presented as walking distance or time

#### Scenario: School distance is an estimate
- **WHEN** nearby primary schools are shown
- **THEN** the panel says the bands are estimates to be confirmed with official sources

### Requirement: Personal match reflects stated priorities
The application SHALL calculate a match score from weights the visitor sets for place signals and value, and MUST show how each priority contributed for a selected home.

ID: REQ-property-map-explorer-009
Source: about/heart-and-soul/v1.md #V1 Ships; about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Adjust a priority
- **WHEN** the visitor changes a weight
- **THEN** the match colours, histogram and ranking update as the control moves

#### Scenario: Explain a score
- **WHEN** the visitor opens a home while match is the chosen measure
- **THEN** the panel lists each weighted priority and its contribution

#### Scenario: Saved place as a priority
- **WHEN** the visitor saves a named place and gives it a weight
- **THEN** straight-line closeness to that place contributes to the score
- **AND** the place is stored only in that browser unless the visitor explicitly includes it in a shared link

### Requirement: Prices can be viewed by year
The application SHALL let the visitor view price per square foot and monthly rent for any published year.

ID: REQ-property-map-explorer-010
Source: about/heart-and-soul/vision.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Move through years
- **WHEN** the visitor moves the year control
- **THEN** map, histogram and list show that year, named on screen, using one fixed colour scale for all years

#### Scenario: Year without coverage
- **WHEN** a source has no data for a class in the chosen year
- **THEN** the application says that class is not published for that year
- **AND** an incomplete year is labelled with its last month

#### Scenario: Measure without yearly data
- **WHEN** the chosen measure has no yearly values
- **THEN** the year control is unavailable and says which measures support it

### Requirement: Search finds homes and places
The application SHALL find homes by name, block, street or HDB estate name, and places by name, tolerating case, punctuation and common abbreviations.

ID: REQ-property-map-explorer-011
Source: about/heart-and-soul/v1.md #Success Criteria
Scope: v1-mandatory

#### Scenario: Block search
- **WHEN** the visitor searches "10 ang mo kio ave 3" and that block exists
- **THEN** it is offered even though the record spells or abbreviates the street differently
- **AND** choosing it moves the map there and opens its panel

#### Scenario: Estate search
- **WHEN** the visitor searches "pinnacle @ duxton" and the background map names that estate
- **THEN** its blocks are offered, each with the estate's name

#### Scenario: Keyboard search
- **WHEN** the visitor presses `/` or Ctrl/Cmd+K outside a text field
- **THEN** search receives focus, and results can be chosen and dismissed by keyboard

### Requirement: Homes can be compared
The application SHALL compare two to four homes side by side using the same measures, showing each figure's period, sample, typical floor area, tenure and lease.

ID: REQ-property-map-explorer-012
Source: about/heart-and-soul/v1.md #V1 Ships
Scope: v1-mandatory

#### Scenario: Compare homes
- **WHEN** the visitor adds a second home to the comparison
- **THEN** both appear with prices, samples, trends and place signals in matching rows
- **AND** a missing value is shown as missing rather than zero

#### Scenario: Periods differ
- **WHEN** compared figures cover different periods
- **THEN** the difference is stated beside them

#### Scenario: Limit reached
- **WHEN** the visitor adds a fifth home
- **THEN** the application keeps the existing four and explains the limit

### Requirement: The address reproduces the view
The application SHALL keep location, context, measure, filters, order, year, priorities, selection and comparison in the page address, and restore them when it is opened.

ID: REQ-property-map-explorer-013
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 5
Scope: v1-mandatory

#### Scenario: Share a view
- **WHEN** a visitor opens an address copied from another browser
- **THEN** the same homes, measure, filters and selection appear
- **AND** saved places are absent unless the sender explicitly included them
- **AND** the recipient is told when a match score omits a private place

#### Scenario: Back button
- **WHEN** the visitor selects a home and then goes back
- **THEN** the previous selection returns without a page reload
- **AND** continuous map movement does not create history entries

#### Scenario: Unusable address values
- **WHEN** an address contains invalid or retired values
- **THEN** valid values apply, the others fall back to defaults, and the application stays usable

#### Scenario: Link from the previous version
- **WHEN** a visitor opens an address created by the previous version
- **THEN** its location, zoom, Sale/Rent choice and priority weights are honoured

### Requirement: Existing browser data carries over
The application SHALL keep theme, priorities and saved places in the browser between visits, start from the previous version's theme and weights on first use, and MUST NOT delete the previous version's values.

ID: REQ-property-map-explorer-014
Source: about/heart-and-soul/architecture.md #3. The Database Is the Integration Backbone
Scope: v1-mandatory

#### Scenario: Returning visitor
- **WHEN** a visitor with stored priorities first opens the new version
- **THEN** equivalent priorities are already set

#### Scenario: Shared link meets saved priorities
- **WHEN** a visitor with saved priorities opens a shared address
- **THEN** the link's priorities apply to that visit and the saved ones are not overwritten
- **AND** the visitor can return to their own or choose to save the link's

#### Scenario: Reload with a private place
- **WHEN** a visitor who scores homes near a private place reloads or goes back
- **THEN** the place is still used, and the address still does not contain it

#### Scenario: Installed previous version
- **WHEN** a browser holding the previous version's offline copy visits twice after cutover
- **THEN** the second visit shows the new version and the previous offline copy is removed

#### Scenario: Storage unavailable
- **WHEN** browser storage is blocked or its content is unreadable
- **THEN** the application starts with defaults and remains fully usable for the visit

### Requirement: Every function is accessible
The application SHALL meet WCAG 2.2 AA and offer every map-only function through the keyboard-operable panel.

ID: REQ-property-map-explorer-015
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md #Goals / Non-Goals
Scope: v1-mandatory

#### Scenario: Without a pointer
- **WHEN** a visitor uses only a keyboard
- **THEN** they can search, change measure, filter, choose a home, read its evidence and compare it
- **AND** focus is visible and returns to its origin when a panel closes

#### Scenario: Colour is not the only signal
- **WHEN** a value is conveyed by colour
- **THEN** the same value is available as text in the list, label or home panel

#### Scenario: Reduced motion
- **WHEN** the device requests reduced motion
- **THEN** the map moves without animation and no information is lost

### Requirement: The application works on phones and without the map engine
The application SHALL support widths from 360 pixels, and keep search, ranking, filters, home panels and the catalog usable when the map cannot be drawn.

ID: REQ-property-map-explorer-016
Source: about/heart-and-soul/architecture.md #6. Fail Safe, Then Explain; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 4
Scope: v1-mandatory

#### Scenario: Phone layout
- **WHEN** the viewport is 360 pixels wide
- **THEN** controls are at least 44 pixels in each direction, no control is off-screen, and the map stays visible above a resizable sheet

#### Scenario: Phone selection
- **WHEN** a phone visitor selects a home
- **THEN** its panel replaces the list in the sheet and the home stays visible above it
- **AND** going back restores the list position and filters

#### Scenario: No WebGL
- **WHEN** the browser cannot draw the map
- **THEN** the list covers the whole island and the application explains why the map is missing

#### Scenario: Index cannot be loaded
- **WHEN** the home data cannot be loaded or fails validation
- **THEN** the application says prices are unavailable, offers a retry, and shows no partial prices

### Requirement: Doubtful locations are not presented as fact
The application SHALL mark homes whose location is approximate, and MUST NOT place homes whose location failed verification on the map or in area figures.

ID: REQ-property-map-explorer-017
Source: about/heart-and-soul/vision.md rule 2
Scope: v1-mandatory

#### Scenario: Failed location
- **WHEN** a home's published location failed verification
- **THEN** search still finds it and its prices, and its panel says the location is unverified instead of showing distances or place scores

#### Scenario: Approximate location
- **WHEN** a home shares a fallback point with other blocks
- **THEN** it is drawn as a point, never as a building, and labelled approximate

### Requirement: No visitor activity leaves the site
The application SHALL load no analytics, advertising or other third-party script.

ID: REQ-property-map-explorer-018
Source: about/heart-and-soul/architecture.md #3. The Database Is the Integration Backbone; openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 10
Scope: v1-mandatory

#### Scenario: Private address content
- **WHEN** an address contains priorities or saved places
- **THEN** no request carries them to another origin

### Requirement: The visitor can tune the colours
The application SHALL let the visitor choose a palette, reverse it, and set where a measure's first colour ends and its last begins, and MUST NOT hide a home or change its value or rank by doing so.

ID: REQ-property-map-explorer-019
Source: openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md Decision 9
Scope: v1-mandatory

#### Scenario: Fit to the homes in view
- **WHEN** most homes in view share one colour and the visitor fits the colours to them
- **THEN** the map, histogram and list spread every colour over those homes
- **AND** the range stays fixed when the map moves, until it is reset

#### Scenario: Change over time
- **WHEN** the visitor stretches the colours of 12-month change
- **THEN** zero keeps the neutral colour

#### Scenario: Shared and remembered
- **WHEN** the visitor shares the address
- **THEN** it carries the palette and ranges
- **AND** the palette alone is remembered for the visitor's next visit

## Source References

- `about/heart-and-soul/vision.md`, `about/heart-and-soul/v1.md`, `about/heart-and-soul/architecture.md`
- `openspec/changes/archive/2026-12-27-rebuild-property-map-v2/design.md`
