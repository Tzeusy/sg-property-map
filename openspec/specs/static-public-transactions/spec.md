# Static Public Transactions

## Purpose

Defines the browsable transactions export dataset produced by the public export pipeline for downstream home-product and data-catalog builders.

## Requirements

### Requirement: Browsable transactions export dataset
The public export pipeline SHALL produce a `transactions_browsable` dataset containing all transaction records with the fields required for data catalog browsing, property transaction dialogs, and spatial search.

ID: REQ-static-public-transactions-001
Source: [Observed] f1b975a:openspec/specs/static-public-transactions/spec.md#Browsable transactions export dataset
Scope: v1-mandatory

#### Scenario: Dataset exported with required fields
- **WHEN** the public export pipeline runs
- **THEN** a `transactions_browsable` dataset is produced containing: transaction_id, project, address, size_sqft, property_type, price_sgd, rent_sgd, psf, contract_date, tenure, floor_level, district, property_id, lat, lon, housing_segment, source
- **AND** the dataset is gzip-compressed and registered in the manifest

#### Scenario: Dataset contract validated
- **WHEN** the export pipeline produces the `transactions_browsable` dataset
- **THEN** the dataset is validated against a Pydantic contract (`TransactionsBrowsableDatasetContract`)
- **AND** contract violations fail the export

#### Scenario: Dataset includes all housing segments
- **WHEN** the dataset is exported
- **THEN** it includes transactions from all housing segments (private and HDB)
- **AND** the `housing_segment` field distinguishes between them

#### Scenario: Dataset coordinates from linked property
- **WHEN** a transaction has a linked `Property` with lat/lon
- **THEN** the exported record includes the property's lat and lon
- **AND** transactions without a linked property or without coordinates have null lat/lon
