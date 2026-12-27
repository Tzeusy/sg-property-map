# RFC 0002: Data Collection and Normalization

**Status:** Accepted  
**Author:** Codex  
**Date:** 2026-04-08

## Summary

The system collects official Singapore government and open-data sources (URA Data Service, HDB via data.gov.sg, OneMap, LTA DataMall, data.gov.sg amenity datasets, Wikipedia reference lists, and OpenStreetMap/Protomaps basemap extracts) through source-aware offline ingestion paths that preserve provenance, respect rate and retry guardrails, and normalize records into shared canonical property, transaction, and geodata models.

## Motivation

The domain is only useful if the collected facts are durable, attributable, and safe to refresh repeatedly. The project therefore treats source safety and normalization integrity as part of the product contract rather than disposable acquisition scripts.

## Design

### Source-safe ingestion

Collection logic must:

- respect source-specific limits where known
- use conservative defaults (`<= 1 req/sec` for documented APIs, `<= 0.5 req/sec` for HTML, concurrency `<= 2`) when no stricter source limit is declared
- apply bounded retries with jittered exponential backoff only for transient failures (`408`, `429`, `5xx`, timeouts, resets)
- cool down rather than hammer repeated `429` or `403` responses
- prefer bulk/snapshot refresh plus local diffing and conditional requests over high-frequency polling
- fail closed on schema drift or unexpected amenity-list shrinkage (refusing lists under half the published record count unless explicitly overridden)

### Normalization goals

The normalization layer should:

- preserve source provenance, release metadata, and freshness timestamps
- reconcile canonical property identity while preserving distinct HDB block and private project identities
- separate observed transaction facts from derived aggregations and estimates
- attach verified coordinates (via OneMap/Nominatim cascade and district/town sanity checks) and canonical geodata layers through explicit services
- publish canonical geodata datasets (`train_station`, `bus_stop`, `bus_route`, `bus_service`, `hawker_centre`, `shopping_mall`, `supermarket`, `sports_facility`, `school`, `preschool`, `childcare`, `hospital`, `park`, `police_station`, `road_line`) for downstream consumers

### Durable outputs

The PostgreSQL persistence model supports public analytical evidence through:

- official URA and HDB Sale and Rent transaction history with effective periods and HDB flat types
- canonical property identity, tenure/lease metadata, and coordinate verification status
- canonical amenities, transit topology, road lines, and freshness metadata
- precomputed accessibility signals across facility families and expressway proximity
- verified exports into `public_export` datasets consumed by `home_products`

## Doctrine Alignment and Sources

This accepted collection contract implements the non-negotiable rules in
[`vision.md`](../../heart-and-soul/vision.md#non-negotiable-rules): persisted
inputs remain traceable to PostgreSQL (rule 1), analytical outputs preserve the
context required for reproducibility (rule 2), collection guardrails are part
of correctness (rule 4), operator credentials stay outside source control and
static outputs (rule 5), normalized facts power every downstream export and
product layer (rule 6), and behavioral changes remain spec-driven (rule 7).
The scope of official transaction and geodata inputs follows
[`v1.md`](../../heart-and-soul/v1.md).

## Integration

Related specs and docs:

- `openspec/specs/data-sources/spec.md`
- `openspec/specs/transaction-data/spec.md`
- `openspec/specs/geodata-operations/spec.md`
- `openspec/specs/lta-datamall-ingestion/spec.md`
- `openspec/specs/decision-intelligence-sources/spec.md`
- `docs/data-model.md`
- `docs/ingestion/README.md`

## Alternatives Considered

### Ad hoc per-source persistence without canonical reconciliation

Rejected because downstream accessibility scoring, static exports, and columnar home products would become coupled to individual upstream schemas.

### Treating collection limits as operational tuning only

Rejected because repeated source blocking breaks refreshes and jeopardizes reliable access to official public datasets.

## V1 Scope

Accepted for v1:

- conservative, source-safe official and open-data collectors (URA, HDB, OneMap, LTA DataMall, data.gov.sg, Wikipedia, Protomaps/OSM `basemap_places`)
- normalization into shared canonical property, transaction, and geodata models in PostgreSQL
- durable history, schema-drift guards, shrinkage refusal, and source provenance

Deferred:

- a generalized ingestion platform for arbitrary countries or commercial listing portals
- real-time event ingestion that bypasses PostgreSQL snapshot persistence
