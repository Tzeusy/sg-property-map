## ADDED Requirements

### Requirement: Official market regime context remains distinct from property evidence
The system SHALL expose compatible official private price/rental indices, the HDB resale index, and HDB median rent as contextual series distinct from property-level transactions, rents, benchmarks, forecasts, and valuations.

ID: REQ-transaction-data-035
Source: docs/decision-intelligence/metric-contracts.md#Market regime
Scope: v1-mandatory

#### Scenario: Compatible official index movement is shown
- **WHEN** a visitor requests a segment with adjacent compatible quarterly observations
- **THEN** the system reports current value, quarter-over-quarter and year-over-year change when available, source release, base/method caveat, and confidence
- **AND** labels the result as broad market context rather than property price movement

#### Scenario: HDB rent context is shown
- **WHEN** a numeric HDB median rent exists for the requested quarter, town, and flat type
- **THEN** the system reports that segmented median and compatible change when available
- **AND** labels it as an official median rather than an index, asking rent, or valuation

#### Scenario: Series are incompatible
- **WHEN** base, methodology, property type, locality, town, flat type, or period compatibility differs
- **THEN** the system does not compute a cross-series change
- **AND** reports the incompatibility or missing segment explicitly

### Requirement: Market regime formulas are deterministic and caveated
The system SHALL use the signed formula revision for compatible quarter-over-quarter, year-over-year, and display-direction classifications and SHALL preserve source precision without implying forecast certainty.

ID: REQ-transaction-data-036
Source: docs/decision-intelligence/metric-contracts.md#Market regime
Scope: v1-mandatory

#### Scenario: Direction classification is derived
- **WHEN** a compatible percentage change is above `+0.25%`, below `-0.25%`, or within that inclusive band
- **THEN** the display class is respectively `rising`, `falling`, or `broadly_flat`
- **AND** the numeric change and threshold revision remain inspectable
