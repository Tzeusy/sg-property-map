# HDB (Housing Development Board) Data Ingestion

**Diagram:** [HDB Ingestion Flow (`./hdb.excalidraw`)](./hdb.excalidraw)

## Source Overview

Singapore public housing rental and resale transaction data, published by the
Housing Development Board (HDB) through the national open data portal
[data.gov.sg](https://data.gov.sg). The datasets provide historical transaction
records for HDB flats across all 26 planning areas in Singapore.

- **Rental dataset** -- approved rental transactions with monthly rent amounts.
- **Resale dataset** -- completed resale transactions with prices, floor area,
  lease details, and flat model metadata.

Both datasets are updated monthly by HDB and made available under the Singapore
Open Data Licence.

## API Details

| Field | Value |
|-------|-------|
| Base URL | `https://data.gov.sg` |
| Download API | `https://api-open.data.gov.sg/v1/public/api/datasets` |
| Fallback API | CKAN Datastore (`/api/action/datastore_search`) |
| Rate limit | **24 RPM** per host |
| Refresh cadence | Monthly |
| License | [Singapore Open Data Licence](https://data.gov.sg/open-data-licence) |

### Authentication

Requests include an `x-api-key` header when configured. The key is read from:

- Environment variable: `DATA_GOV_SG_API_KEY`
- Pydantic settings field: `data_gov_sg_api_key`

The API also works without a key at lower rate limits, but authenticated
requests are recommended for production use.

## Dataset IDs

| Dataset | Source Key | Dataset ID | Family |
|---------|-----------|------------|--------|
| HDB Rental | `hdb_rental` | `d_c9f57187485a850908655db0e8cfe651` | `rental` |
| HDB Resale | `hdb_resale` | `d_8b84c4ee58e3cfc0ece0d773c8ca6abc` | `resale` |

Source identifiers follow the pattern `hdb-public-housing:<dataset_id>`.

## Dual Fetch Strategy

The collector (`HdbSnapshotCollector`) implements a primary/fallback pattern to
maximize reliability.

### Primary: Dataset Download API

1. **Initiate download** -- `POST /api/datasets/{dataset_id}/initiate-download`
   with optional `x-api-key` header. Returns either an immediate download URL or
   a signal to poll.
2. **Poll for completion** -- if no URL is returned, poll
   `GET /api/datasets/{dataset_id}/poll-download` at 1-second intervals (up to
   10 attempts by default). The response `data.url` field contains the CSV
   download link once ready.
3. **Download CSV** -- fetch the CSV file from the signed URL.
4. **Parse** -- `csv.DictReader` parses the CSV content into row dicts.

This path is preferred because it retrieves the entire dataset in one bulk
transfer, minimizing API calls.

### Fallback: CKAN Datastore Search Pagination

If the download API fails (timeout, server error, empty response), the collector
falls back to CKAN pagination:

1. **Page through** -- `GET /api/action/datastore_search` with parameters:
   - `resource_id` = dataset ID
   - `limit` = page size (default 100)
   - `offset` = pagination cursor
2. **Accumulate** -- rows are appended until `offset >= total`.

This path is slower (many small requests) but provides a reliable backup when
the download API is unavailable.

### Retry and Circuit Breaker

Both strategies share the same resilience layer:

| Parameter | Default |
|-----------|---------|
| Max retries | 5 |
| Retry base delay | 1 s |
| Retry cap | 60 s |
| Backoff | Exponential (2x) with jitter |
| Transient codes | 408, 429, 500, 502, 503, 504 |
| Throttle codes | 403, 429 |
| Throttle cooldown base | 60 s |
| Throttle cooldown cap | 3600 s |
| Circuit breaker threshold | 3 consecutive throttle failures |
| Circuit breaker min cooldown | 300 s |

Retry-After headers are respected when present.

## Data Schema

### Rental Columns

| Column | Description | Example |
|--------|-------------|---------|
| `rent_approval_date` | Month of approved rental (YYYY-MM) | `2024-01` |
| `town` | HDB planning area | `ANG MO KIO` |
| `block` | Block number | `123` |
| `street_name` | Street name | `ANG MO KIO AVE 3` |
| `flat_type` | Flat type category | `3 ROOM` |
| `monthly_rent` | Monthly rent in SGD | `2500` |

**Identity key** (dedup): `rent_approval_date` + `town` + `block` + `street_name` + `flat_type`

### Resale Columns

| Column | Description | Example |
|--------|-------------|---------|
| `month` | Transaction month (YYYY-MM) | `2024-01` |
| `town` | HDB planning area | `BEDOK` |
| `flat_type` | Flat type category | `4 ROOM` |
| `block` | Block number | `456` |
| `street_name` | Street name | `BEDOK NORTH AVE 1` |
| `storey_range` | Storey range | `07 TO 09` |
| `floor_area_sqm` | Floor area in square meters | `92` |
| `flat_model` | Flat model | `New Generation` |
| `lease_commence_date` | Year lease commenced | `1984` |
| `remaining_lease` | Remaining lease duration | `57 years 03 months` |
| `resale_price` | Resale price in SGD | `480000` |

**Identity key** (dedup): `month` + `town` + `block` + `street_name` + `flat_type` + `storey_range` + `floor_area_sqm` + `flat_model` + `lease_commence_date`

## Post-Fetch Processing

After rows are fetched (by either strategy), the pipeline performs:

1. **Schema contract validation** -- verifies all required columns are present
   in the payload. Missing columns raise `HdbSchemaContractError` with a
   `schema_drift` signal.

2. **Row canonicalization** -- keys are sorted, string values are stripped of
   whitespace.

3. **Snapshot deduplication** -- each row gets an `identity_key` (SHA-256 of
   identity fields) and a `content_fingerprint` (SHA-256 of full row). Within a
   run context, rows with unchanged content fingerprints are skipped.

4. **Transaction normalization** (`HdbTransactionCollector`) -- converts raw
   rows into `Transaction` ORM records:
   - Floor area converted from sqm to sqft (multiplier: 10.7639)
   - PSF computed as price-or-rent / size_sqft
   - Contract date parsed from YYYY-MM to first-of-month datetime

5. **Location resolution** -- three-tier geocoding:
   - **Block geocoding** -- `GeocodingService` resolves `"{block} {street_name}, Singapore"` via registry/cache/OneMap/Nominatim cascade
   - **Town centroid fallback** -- deterministic centroids for all 26 HDB towns
   - **Unresolved** -- lat/lon set to null if both tiers fail

6. **Property resolution** -- `PropertyResolver` maps each transaction to a
   `property_id` in the properties table, creating new entries as needed.

7. **Persistence** -- deduplicated transactions are bulk-inserted into the
   `transactions` table with `housing_segment = 'hdb'`.

## Source Configuration

Both datasets are configured in `config/sources.yaml` under `hdb_rental` and
`hdb_resale`. Key fields:

```yaml
hdb_rental:
  name: HDB Rental
  type: government
  compliance_mode: api
  collection_strategy: http
  base_url: https://data.gov.sg
  rate_limit_rpm: 24
  dataset_id: d_c9f57187485a850908655db0e8cfe651
  dataset_family: rental
  extraction_method: datastore_search
  refresh_cadence: monthly
  license:
    name: Singapore Open Data Licence
    url: https://data.gov.sg/open-data-licence
  required_columns:
    - rent_approval_date
    - town
    - block
    - street_name
    - flat_type
    - monthly_rent
```

## Key Source Files

| File | Purpose |
|------|---------|
| `src/main/collectors/hdb.py` | `HdbSnapshotCollector` -- dual-strategy fetch, snapshot dedup |
| `src/main/collectors/hdb_transactions.py` | `HdbTransactionCollector` -- normalization, geocoding, persistence |
| `src/main/services/hdb_source_registry.py` | Source definition loading, schema contract validation |
| `config/sources.yaml` | Dataset configuration (IDs, rate limits, required columns) |
