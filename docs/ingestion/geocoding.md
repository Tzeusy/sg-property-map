# Geocoding Service

Resolves latitude/longitude coordinates for Singapore property listing addresses using a 4-tier cascading lookup. Each tier is tried in order; the first successful result is returned and cached for future use.

**Diagram:** [Geocoding Flow (`./geocoding.excalidraw`)](./geocoding.excalidraw)

## Source: `src/main/services/geocoding.py`

The `GeocodingService` class implements the cascade. A factory function `create_geocoding_service()` wires credentials from application settings.

---

## Tier 1: Development Registry

**Source**: `config/shortlist.yaml`

Pre-set coordinates for known target developments. This is the fastest and most reliable tier -- a pure in-memory dictionary lookup with no I/O.

| Field | Example |
|-------|---------|
| Canonical name | `One Shenton` |
| Aliases | `One Shenton Way`, `1 Shenton`, `ONE SHENTON` |
| Address | `1 Shenton Way, Singapore 068803` |
| Coordinates | `[1.2793, 103.8506]` |

**Matching**: The `DevelopmentRegistry.match(project)` method checks the project name against canonical names and aliases (case-insensitive). Garbled portal strings like `"2 Bed Condo for Rent inOne Shenton"` are cleaned before matching.

**Confidence**: `1.0` (highest). These are manually verified coordinates.

---

## Tier 2: Geocode Cache

**Source**: PostgreSQL `geocode_cache` table (`src/main/models/geocode_cache.py`)

Previously resolved results persisted across pipeline runs. Avoids repeated API calls for addresses already seen.

### Schema

| Column | Type | Description |
|--------|------|-------------|
| `id` | `Integer` (PK) | Auto-increment primary key |
| `lookup_key` | `String` (unique index) | Normalized `"project \| address"` key |
| `project` | `String` (nullable) | Original project name |
| `address` | `String` (nullable) | Original address string |
| `lat` | `Float` | Latitude |
| `lon` | `Float` | Longitude |
| `provider` | `String` | Which upstream provider resolved this (`onemap`, `nominatim`) |
| `confidence` | `Float` (nullable) | Confidence score from the original resolution |
| `resolved_at` | `DateTime` | Timestamp of original resolution |

**Lookup key construction**: `_make_lookup_key(project, address)` lowercases and joins non-empty parts with `" | "`. For example, project `"One Shenton"` and address `"1 Shenton Way"` produces `"one shenton | 1 shenton way"`.

**Confidence**: Inherits from the original provider (0.9 for OneMap, 0.7 for Nominatim).

**TTL**: No automatic expiry. Entries persist indefinitely. Duplicate inserts (same `lookup_key`) are silently caught via `IntegrityError` rollback.

---

## Tier 3: OneMap API (Singapore Government)

Singapore's official government geocoding service, built on top of the national address database.

| Parameter | Value |
|-----------|-------|
| Search endpoint | `https://www.onemap.gov.sg/api/common/elastic/search` |
| Auth endpoint | `https://www.onemap.gov.sg/api/auth/post/getToken` |
| Auth method | Email/password (env: `ONEMAP_EMAIL`, `ONEMAP_PASSWORD`) |
| Token lifetime | ~3 days (server-provided Unix timestamp expiry) |
| Rate limit | 250 req/min official, **capped at 200 req/min** (0.3s minimum interval) |

### Authentication

The `OneMapTokenManager` handles token lifecycle:

1. Obtains a Bearer token via POST to the auth endpoint with email/password credentials.
2. Caches the token in memory until its expiry timestamp.
3. On auth failure, enforces a 5-minute cooldown before retrying to avoid hammering the endpoint.
4. If credentials are not configured (`ONEMAP_EMAIL`/`ONEMAP_PASSWORD` empty), the tier still attempts unauthenticated requests.

### Request

```
GET /api/common/elastic/search
  ?searchVal=<address>
  &returnGeom=Y
  &getAddrDetails=Y
Authorization: Bearer <token>
```

### Response parsing

Takes the first result from the `results` array and extracts `LATITUDE` / `LONGITUDE` fields.

**Confidence**: `0.9`. High confidence because OneMap uses Singapore's authoritative address database, but not 1.0 because the search may return a nearby match rather than the exact building.

### Error handling

| Condition | Behavior |
|-----------|----------|
| HTTP 429 | Rate limit failure, exponential backoff (base 5s) |
| HTTP 401/403 | Auth failure, exponential backoff (base 15s) |
| HTTP 408/5xx | Transient failure, exponential backoff (base 2s) |
| Timeout/connection error | Transient failure, exponential backoff (base 2s) |
| Empty results | No error -- falls through to Tier 4 |

---

## Tier 4: Nominatim (OpenStreetMap)

Community-maintained OpenStreetMap geocoding. Used as a last resort when OneMap fails or returns no results.

| Parameter | Value |
|-----------|-------|
| Endpoint | `https://nominatim.openstreetmap.org/search` |
| User-Agent | `property-agent/0.1.0` (required by Nominatim usage policy) |
| Rate limit | **1 req/sec** (strict, per Nominatim ToS) |
| Auth | None |

### Request

```
GET /search
  ?q=<address>, Singapore
  &format=json
  &limit=1
  &countrycodes=sg
User-Agent: property-agent/0.1.0
```

### Response parsing

Takes the first result from the JSON array and extracts `lat` / `lon` fields.

**Confidence**: `0.7`. Lower than OneMap because OSM coverage for Singapore building-level addresses is less complete, and results may geocode to a street or neighborhood centroid rather than the exact building.

### Error handling

| Condition | Behavior |
|-----------|----------|
| HTTP 403/429 | Rate limit failure, exponential backoff (base 5s) |
| HTTP 408/5xx | Transient failure, exponential backoff (base 2s) |
| Timeout/connection error | Transient failure, exponential backoff (base 2s) |
| Empty results | Resolution fails -- returns `None` |

---

## Circuit Breaker

Both OneMap and Nominatim use a shared adaptive backoff/circuit-breaker mechanism:

- **Exponential backoff** with per-failure-type base delays (rate_limit: 5s, auth: 15s, transient: 2s), multiplier 2x, capped at 300s.
- **Circuit opens** after 3 consecutive failures. Minimum circuit cooldown is 120s, doubling per additional failure, capped at 900s.
- **Recovery**: A single successful response resets the failure counter and clears all cooldowns.

---

## Confidence Score Summary

| Tier | Provider | Confidence | Rationale |
|------|----------|------------|-----------|
| 1 | Development Registry | `1.0` | Manually verified coordinates |
| 2 | Geocode Cache | Inherited | Preserves original provider score |
| 3 | OneMap | `0.9` | Authoritative SG address database |
| 4 | Nominatim | `0.7` | Community OSM data, less precise |

---

## Observability

All tiers are instrumented with OpenTelemetry spans under the `property-agent.services.geocoding` tracer:

- `geocoding.resolve` -- top-level span with `project`, `address`, `cache_hit`, `provider` attributes
- `geocoding.onemap_auth` -- OneMap token acquisition
- `geocoding.onemap` -- OneMap search request with `latency_ms`, `result_count`, `http.status_code`
- `geocoding.nominatim` -- Nominatim search request with the same attributes

Structured logging via `structlog` with the `service=geocoding` binding.
