# Operator Reference: Community-Facility Geodata Overlays

## Overview

This document covers the expanded community-facility geodata datasets introduced by the
`schools-hospitals-police-geodata-overlays` OpenSpec change. It describes source IDs,
geocoding expectations, and operator trigger keys for the six new dataset families:
school, preschool, childcare, hospital, park, and police station.

## Source IDs and Extraction Methods

| Dataset key      | Extraction method      | Primary source ID / URL                                          |
|------------------|------------------------|------------------------------------------------------------------|
| `school`         | `data_gov_sg_api`      | `d_688b934f82c1059ed0a6993d2a829089`                             |
| `preschool`      | `data_gov_sg_api`      | `d_61eefab99958fd70e6aab17320a71f1c`                             |
| `childcare`      | `data_gov_sg_api`      | `d_5d668e3f544335f8028f546827b773b4`                             |
| `hospital`       | `wikipedia_hospitals`  | `https://en.wikipedia.org/wiki/List_of_hospitals_in_Singapore`   |
| `park`           | `basemap_places`       | OpenStreetMap, from `build/map-assets`                           |
| `police_station` | `data_gov_sg_api`      | `d_83525629a0051cffb0d3979b1cbfea96`                             |

All six datasets are configured in `config/geodata_sources.yaml` with a `fixture_json`
fallback under `config/geodata_baselines/`.

## Extraction Method Registry

The system supports seven extraction methods for geodata source payloads:

| Method                   | Used by                                |
|--------------------------|----------------------------------------|
| `fixture_json`           | All datasets (fallback)                |
| `data_gov_sg_api`        | school, preschool, childcare, police_station, hawker_centre, sports_facility |
| `basemap_places`         | park, supermarket                      |
| `lta_datamall_api`       | bus_stop, bus_route, bus_service       |
| `shapefile`              | train_station, train_station_exit      |
| `wikipedia_shopping_malls` | shopping_mall                        |
| `wikipedia_hospitals`    | hospital                               |

Any unrecognized extraction method raises `ValueError: Unsupported extraction method`.


`basemap_places` needs `uv run map-assets-refresh` to have run; it makes no requests itself.

A list under half the size of the published one is refused and the published one stays in
use. Pass `geo-baseline-load --accept-smaller` once you have checked that the drop is real.

## Geocoding Expectations

### Datasets that require geocoding (non-coordinate sources)

| Dataset     | Geocoding trigger                          | Query fields         |
|-------------|--------------------------------------------|----------------------|
| `school`    | Source rows lack lat/lon; CSV format       | `school_name`, `address`, `postal_code` |
| `preschool` | Source rows lack lat/lon; CSV format       | `preschool_name`, `address`, `postal_code` |
| `childcare` | Source rows lack lat/lon; CSV format       | `childcare_name`, `address`, `postal_code` |
| `hospital`  | Names extracted from Wikipedia; no coordinates | hospital name + "Singapore" query variants |

Geocoding uses bounded exponential backoff with jitter. Unresolved rows are:
- Marked with `lifecycle_state: degraded`
- Excluded from map-ready amenities publication
- Captured in `load_report["unresolved_names"]` for diagnostics

### Datasets that use source coordinates directly (no geocoding)

| Dataset          | Coordinate source                    |
|------------------|--------------------------------------|
| `park`           | OpenStreetMap point in the basemap   |
| `police_station` | GeoJSON `geometry.coordinates`       |

No geocoding service is invoked for these datasets.

## Operator Trigger Keys

Each dataset-level ingestion job has a dedicated trigger key and API endpoint.

| Job key                              | Dataset scope  | Trigger endpoint                                                        |
|--------------------------------------|----------------|-------------------------------------------------------------------------|
| `geodata_school_ingestion`           | `school`       | `POST /api/pipeline/trigger-ingestions/geodata_school_ingestion`        |
| `geodata_preschool_ingestion`        | `preschool`    | `POST /api/pipeline/trigger-ingestions/geodata_preschool_ingestion`     |
| `geodata_childcare_ingestion`        | `childcare`    | `POST /api/pipeline/trigger-ingestions/geodata_childcare_ingestion`     |
| `geodata_hospital_ingestion`         | `hospital`     | `POST /api/pipeline/trigger-ingestions/geodata_hospital_ingestion`      |
| `geodata_park_ingestion`             | `park`         | `POST /api/pipeline/trigger-ingestions/geodata_park_ingestion`          |
| `geodata_police_station_ingestion`   | `police_station` | `POST /api/pipeline/trigger-ingestions/geodata_police_station_ingestion` |

All dataset-level triggers return HTTP 202 on acceptance and require operator auth.

### Bulk trigger

`POST /api/pipeline/trigger-ingestions` dispatches all canonical jobs including all six
community-facility ingestion jobs plus baseline, publish, and URA/HDB sync jobs.

### Scheduler cadence

Community-facility freshness refresh is registered as:

```
job_id:   geodata_community_facility_refresh
schedule: monthly, day 1, 03:30 SGT
```

This job runs after transport, food-retail, and sports-facility refreshes and before
canonical publish at 04:30 SGT.

## Status Keys

Static ingestion status rows (in the `static_ingestion_status` table) are keyed as:

| Status key                         | Description                        |
|------------------------------------|------------------------------------|
| `geodata_school_ingestion`         | Last school dataset run result     |
| `geodata_preschool_ingestion`      | Last preschool dataset run result  |
| `geodata_childcare_ingestion`      | Last childcare dataset run result  |
| `geodata_hospital_ingestion`       | Last hospital dataset run result   |
| `geodata_park_ingestion`           | Last park dataset run result       |
| `geodata_police_station_ingestion` | Last police-station dataset run result |

Status values: `never` (initial), `success`, `fail`, `degraded`.

## API Layer: Facility Types

The `/api/geo/amenities` endpoint accepts `facility_type` values for all six community types:

```
GET /api/geo/amenities?facility_type=school
GET /api/geo/amenities?facility_type=preschool
GET /api/geo/amenities?facility_type=childcare
GET /api/geo/amenities?facility_type=hospital
GET /api/geo/amenities?facility_type=park
GET /api/geo/amenities?facility_type=police_station
```

- Unresolved rows (missing canonical coordinates) are excluded from map responses.
- Invalid `facility_type` values return HTTP 422.

## Frontend Geo Overlay Controls

The Geo Overlays section of the map controls panel includes toggles for:

- Schools
- Preschools
- Childcare
- Hospitals
- Parks
- Police Stations

These are grouped as "Community Facilities" with a master toggle. Each overlay can be
enabled or disabled independently. The as-of date is displayed when any overlay is active.
