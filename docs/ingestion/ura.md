# URA Data Source Ingestion

## Source Overview

The **Urban Redevelopment Authority (URA)** is Singapore's national land-use planning authority. Its Data Service provides official private residential property transaction records, covering both sale and rental contracts. This is the primary market benchmarking source for PSF (price per square foot) analysis in the pipeline.

Unlike portal collectors that inherit from `BaseCollector`, the URA collector (`UraApiCollector`) is a standalone class that handles fetching, normalization, deduplication, and persistence in a single `collect_and_persist()` call. Records are written to the `transactions` table (not `listings`).

**Diagram:** [URA Ingestion Flow (`./ura.excalidraw`)](./ura.excalidraw)

## API Details

| Property       | Value                                                        |
|----------------|--------------------------------------------------------------|
| Base URL       | `https://eservice.ura.gov.sg/uraDataService`                 |
| Token endpoint | `GET /insertNewToken/v1`                                     |
| Data endpoint  | `GET /invokeUraDS/v1`                                        |
| Rate limit     | 120 RPM                                                      |
| Auth header    | `AccessKey` (env var: `URA_API_ACCESS_KEY`)                  |
| Token lifetime | 24 hours (cached per collector lifecycle)                    |
| Timeout        | 60 seconds per request                                       |
| Source config  | `config/sources.yaml` key: `ura`                             |

### Authentication

1. The collector sends a `GET` request to `/insertNewToken/v1` with the `AccessKey` header.
2. The API returns `{"Result": "<token>"}`.
3. The token is cached in-memory and reused for all subsequent data requests within the same collector run (tokens are valid for 24 hours).
4. Both `AccessKey` and `Token` headers are sent on every data request.

## Datasets

### Sale Transactions (`PMI_Resi_Transaction`)

Sale data covers all private residential property transactions filed with URA. The API partitions records into **4 batches** by postal district:

| Batch | Coverage                         |
|-------|----------------------------------|
| 1     | Postal districts (group 1 of 4)  |
| 2     | Postal districts (group 2 of 4)  |
| 3     | Postal districts (group 3 of 4)  |
| 4     | Postal districts (group 4 of 4)  |

Query parameters: `service=PMI_Resi_Transaction&batch=<1-4>`

### Rental Transactions (`PMI_Resi_Rental`)

Rental data is partitioned by **quarterly reference period** using 2-digit year + quarter notation (e.g. `25q1` for 2025 Q1). The collector generates all quarters for the past 5 years and fetches each one sequentially.

Query parameters: `service=PMI_Resi_Rental&refPeriod=<yyqN>`

### Dataset Scope

The `collect_and_persist()` method accepts a `dataset` parameter:

| Scope      | Behavior                                         |
|------------|--------------------------------------------------|
| `"sale"`   | Fetches batches 1-4 only                         |
| `"rental"` | Fetches all quarterly periods (5-year lookback)   |
| `"all"`    | Fetches sale batches first, then rental quarters  |

## Rate Limiting and Resilience

The URA collector implements multiple layers of protection:

- **Staggered batch delays**: 2-5 seconds (randomized) between consecutive batch/quarter requests to stay well within the 120 RPM limit.
- **Exponential backoff with jitter**: On transient failures (429, 5xx, timeouts, transport errors), retries up to 3 times with exponential backoff (base 2s, cap 30s, jittered).
- **Non-transient errors**: 4xx errors (except 408/429) are raised immediately without retry.
- **Per-batch error isolation**: A failed batch/quarter is logged and skipped; the collector continues with remaining batches.
- **Optional timeout**: The caller can set an overall deadline via `timeout_seconds`.

## Data Schema

### Raw API Response Structure

The URA API returns project-grouped results:

```json
{
  "Result": [
    {
      "project": "MARINA ONE RESIDENCES",
      "street": "MARINA WAY",
      "transaction": [
        {
          "contractDate": "0125",
          "area": "101 - 150",
          "price": "2,350,000",
          "propertyType": "Condominium",
          "tenure": "99 yrs lease commencing from 2014",
          "floorRange": "16-20",
          "district": "01"
        }
      ]
    }
  ]
}
```

Rental responses use `"rental"` (or `"transaction"`) as the nested key, with `"areaSqm"`, `"leaseDate"`, and `"monthlyRent"` (or `"rent"`) fields instead.

### Normalization

Each raw record is normalized to a `Transaction` ORM object:

| Transaction Field  | Raw Source Field(s)           | Transformation                                  |
|--------------------|-------------------------------|--------------------------------------------------|
| `project`          | `project`                     | Stripped                                          |
| `address`          | `street`                      | Stripped                                          |
| `size_sqft`        | `area` / `areaSqm`           | Parse sqm range (midpoint), convert to sqft (x 10.7639) |
| `property_type`    | `propertyType`                | Normalized: Condominium/Apartment/EC -> `"condo"` |
| `price_sgd`        | `price`                       | Sale only; comma/currency stripped                |
| `rent_sgd`         | `monthlyRent` / `rent`        | Rental only; comma/currency stripped              |
| `psf`              | (computed)                    | `price_sgd / size_sqft` or `rent_sgd / size_sqft` |
| `contract_date`    | `contractDate` / `leaseDate`  | MMYY -> `datetime(20YY, MM, 1)` UTC              |
| `tenure`           | `tenure`                      | Passed through                                    |
| `floor_level`      | `floorRange`                  | Passed through (e.g. `"16-20"`)                  |
| `district`         | `district`                    | Passed through (postal district code)             |
| `source`           | (constant)                    | `"URA"`                                           |
| `property_id`      | (resolved)                    | Via `PropertyResolver` (fuzzy name matching)      |

### Area Parsing

The URA API encodes area in square metres with several formats:

| Format     | Example       | Interpretation          |
|------------|---------------|-------------------------|
| Range      | `"101 - 150"` | Midpoint: 125.5 sqm     |
| Compact    | `"190-200"`   | Midpoint: 195 sqm       |
| Open upper | `">300"`      | Treated as 300 sqm       |
| Open lower | `"<=100"`     | Treated as 100 sqm       |
| Single     | `"60"`        | 60 sqm                  |

All values are converted to square feet by multiplying by 10.7639.

### Contract Date Parsing

Contract dates are encoded as 4-character MMYY strings (e.g. `"0125"` = January 2025). Parsed to `datetime(2025, 1, 1, tzinfo=UTC)`, then stored as naive datetime.

## Deduplication

Deduplication uses an in-memory fingerprint set loaded once at the start of each collection run. The fingerprint tuple differs by dataset:

**Sale fingerprint**: `("sale", project, contract_date, size_sqft, price_sgd)`

**Rental fingerprint**: `("rental", project, contract_date, size_sqft, rent_sgd)`

The flow:

1. Load all existing fingerprints from the `transactions` table in a single query.
2. For each normalized transaction, compute its fingerprint.
3. If the fingerprint exists in the set, skip (duplicate).
4. If new, bulk-insert via `INSERT` and add the fingerprint to the in-memory set.
5. Fingerprints accumulate across batches within a single run, preventing cross-batch duplicates.

## Property Resolution

Each new transaction is linked to a canonical `Property` record via `PropertyResolver`:

1. Look up the project name in the resolution cache (shared across the entire collector run).
2. On cache miss, `PropertyResolver.resolve()` tries exact alias match, exact canonical match, fuzzy match (rapidfuzz, threshold 93%), and shortlist registry match.
3. If no match is found, a new `Property` record is created with `unresolved` status.
4. The resolved `property_id` is cached for subsequent transactions with the same project name.

## Persistence

Records are inserted incrementally -- each batch (sale) or quarter (rental) is flushed to the database immediately after normalization and dedup, rather than accumulating all records in memory. This bounds memory usage for large datasets.

The final `UraSyncResult` reports:
- `total_fetched`: Total raw records retrieved across all batches/quarters
- `inserted`: New records persisted
- `duplicates_skipped`: Records matching existing fingerprints

## Source Configuration

From `config/sources.yaml`:

```yaml
ura:
  name: URA
  type: government
  compliance_mode: api
  collection_strategy: http
  base_url: https://eservice.ura.gov.sg/uraDataService
  rate_limit_rpm: 120
  expected_min_yield: 0
```

The `expected_min_yield: 0` reflects that URA data does not produce listings (it produces transactions), so the standard listing-yield health check does not apply.

## Key Source Files

| File | Purpose |
|------|---------|
| `src/main/collectors/ura.py` | URA API collector implementation |
| `src/main/models/transaction.py` | Transaction ORM model |
| `src/main/services/property_resolver.py` | Canonical property resolution |
| `config/sources.yaml` | Source configuration |
