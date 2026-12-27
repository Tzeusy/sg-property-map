# Amenities & Geodata Ingestion

Amenity data powers property proximity scoring: each listing is scored against
nearby hawker centres, supermarkets, schools, parks, hospitals, shopping malls,
and other facilities. This document describes the data sources, extraction
methods, and fallback strategy.

**Diagram:** [Amenities Ingestion Flow (`./amenities.excalidraw`)](./amenities.excalidraw)

## Source overview

All amenity datasets follow a **primary + fallback** pattern defined in
`config/geodata_sources.yaml`. The ingestion engine (`src/main/geodata/source_config.py`)
loads the policy for each dataset key, attempts the primary source, and falls
back to fixture JSON when the primary is unavailable.

Three extraction methods supply amenity data:

| Method | Sources | Auth | Rate limit |
|--------|---------|------|------------|
| `data_gov_sg_api` | data.gov.sg open datasets | `x-api-key` header (`DATA_GOV_SG_API_KEY` env var) | 24 RPM |
| `wikipedia_*` | Wikipedia list pages via MediaWiki API | None (public) | Polite UA, no burst |
| `fixture_json` | Pre-generated JSON in `config/geodata_baselines/` | None (local) | N/A |

OneMap Themes API (`onemap_themes_api`) is available as an alternative amenity
layer but is not currently the primary for any amenity dataset. It requires a
Bearer token obtained from OneMap credentials (`ONEMAP_EMAIL` / `ONEMAP_PASSWORD`).

---

## data.gov.sg API

**Base URL**: `https://api-open.data.gov.sg/v1/public/api/datasets`

**Authentication**: `x-api-key` header. The key is read from the `DATA_GOV_SG_API_KEY`
environment variable.

**Rate limit**: 24 requests per minute.

**Protocol** (initiate-download / poll-download):

1. `GET /{dataset_id}/initiate-download` -- returns a download URL or signals
   that the file is being prepared.
2. If no URL is returned, poll `GET /{dataset_id}/poll-download` every 3 seconds
   (up to 10 attempts, 60 second timeout).
3. Download the file from the returned URL.
4. Parse the response (GeoJSON or CSV) into row dicts.
5. For datasets without coordinates (schools, preschools, childcare), geocode
   each row via the app's geocoding service (OneMap first, Nominatim fallback)
   with up to 3 retry passes and exponential backoff.

### Dataset IDs

| Dataset | ID | Type | Adapter |
|---------|----|------|---------|
| Hawker Centres | `d_4a086da0a5553be1d89383cd90d07ecd` | Amenity | `hawker_centre` |
| Supermarkets | none: OpenStreetMap, from the map basemap (`basemap_places`) | Amenity | `supermarket` |
| Sports Facilities | `d_2cfb0867cdeb2b7303068995699dc33b` | Amenity | `sports_facility` |
| Schools (MOE) | `d_688b934f82c1059ed0a6993d2a829089` | Education | `school` |
| Preschools (ECDA) | `d_61eefab99958fd70e6aab17320a71f1c` | Education | `preschool` |
| Childcare (ECDA) | `d_5d668e3f544335f8028f546827b773b4` | Education | `childcare` |
| Parks | none: OpenStreetMap, from the map basemap (`basemap_places`) | Recreation | `park` |
| Police Stations | `d_83525629a0051cffb0d3979b1cbfea96` | Services | `police_station` |

---

## Wikipedia sources

Wikipedia list pages provide names for facility types that have no official
government open-data dataset.

| Facility | Wikipedia page | Adapter |
|----------|---------------|---------|
| Shopping Malls | `List_of_shopping_malls_in_Singapore` | `shopping_mall` |
| Hospitals | `List_of_hospitals_in_Singapore` | `hospital` |

**Extraction flow**:

1. Call the MediaWiki API (`https://en.wikipedia.org/w/api.php`) with
   `action=parse&prop=wikitext&format=json&formatversion=2` and the page title.
2. Parse the returned wikitext: scan for `*`-prefixed list items, resolve
   `[[wikilinks]]` to plain text, strip references and markup.
3. Deduplicate extracted names (case-insensitive). For hospitals, filter to
   entries containing the word "hospital".
4. Geocode each name via the app's geocoding service (OneMap Search first,
   Nominatim fallback). Up to 3 retry passes with progressive query expansion
   (e.g. appending "shopping mall, Singapore" or "hospital, Singapore").
5. Shopping mall geocoding also consults a manual location-overrides file
   (`config/geodata_baselines/shopping_mall_location_overrides.yaml`) for
   entries that geocoders consistently fail to resolve.
6. A minimum geocode coverage of 60% is required; below that the source raises
   an error and the fallback fixture is used.

**User-Agent**: `PropertyAgent/1.0 (https://github.com/Tzeusy/sg-property-map)`

---

## OneMap Themes API

**Base URL**: `https://www.onemap.gov.sg/api/public/themesvc`

**Endpoint**: `GET /retrieveTheme?queryName={theme_name}`

**Authentication**: Bearer token from OneMap credentials.

OneMap Themes provides geocoded amenity layers as an alternative or fallback
source. It is not currently the primary for any amenity dataset in
`geodata_sources.yaml`, but the extraction method (`onemap_themes_api`) is
fully implemented in `source_config.py` and can be activated by editing the
YAML config.

---

## Fallback: fixture JSON files

Every amenity dataset has a fixture JSON fallback in `config/geodata_baselines/`.
These are pre-generated snapshots that provide a known-good baseline when API
sources are unreachable, rate-limited, or return degraded data.

Fixture files for amenity datasets:

| Dataset | Fixture path |
|---------|-------------|
| Hawker Centres | `config/geodata_baselines/hawker_centres.json` |
| Supermarkets | `config/geodata_baselines/supermarkets.json` |
| Sports Facilities | `config/geodata_baselines/sports_facilities.json` |
| Schools | `config/geodata_baselines/schools.json` |
| Preschools | `config/geodata_baselines/preschools.json` |
| Childcare | `config/geodata_baselines/childcare_centres.json` |
| Parks | `config/geodata_baselines/parks.json` |
| Police Stations | `config/geodata_baselines/police_stations.json` |
| Shopping Malls | `config/geodata_baselines/shopping_malls.json` |
| Hospitals | `config/geodata_baselines/hospitals.json` |

Fixtures are loaded with `_load_fixture_payload()` which reads and JSON-parses
the file with no network access required.

---

## Key source files

| File | Purpose |
|------|---------|
| `src/main/geodata/source_config.py` | Source policy loader, API fetch logic, parsing, geocoding |
| `config/geodata_sources.yaml` | Primary/fallback source definitions per dataset |
| `config/amenity_sources.yaml` | Operational source selection and scorecard linkage |
| `config/geodata_baselines/` | Fixture JSON files (fallback data) |
| `src/main/geodata/adapters.py` | Adapter registry (`GEO_DATASET_KEYS`) |
| `src/main/services/geocoding.py` | Geocoding service (OneMap, Nominatim) |
