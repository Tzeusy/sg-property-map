# LTA DataMall Ingestion Flow

**Diagram:** [LTA Ingestion Flow (`./lta.excalidraw`)](./lta.excalidraw)

## Source Overview

The Land Transport Authority (LTA) DataMall provides Singapore transport infrastructure data used for property amenity scoring. The system ingests bus stops, bus routes, bus services, train stations, and train station exits to build a unified transport amenity layer that feeds proximity calculations for property listings.

## Data Streams

LTA transport data enters the system through three distinct streams that converge into a common normalization and persistence path.

### Stream 1: LTA DataMall API (Bus Data)

Live API endpoints for bus infrastructure.

| Parameter | Value |
|-----------|-------|
| Base URL | `https://datamall2.mytransport.sg/ltaodataservice/` |
| Authentication | `AccountKey` header |
| Environment variable | `LTA_DATAMALL_API_KEY` |
| Rate limit | 1.0 sec minimum interval between requests |
| Request timeout | 60 seconds |
| Pagination | `$skip` query parameter, 500 records per page |
| Termination | Empty `value` array in JSON response |

#### Endpoints

| Dataset | Endpoint (`dataset_id`) | Adapter | Description |
|---------|------------------------|---------|-------------|
| Bus Stops | `BusStops` | `bus_stop` | Stop locations with codes, descriptions, lat/lon |
| Bus Routes | `BusRoutes` | `bus_route` | Route-stop mappings (composite key: ServiceNo + Direction + StopSequence) |
| Bus Services | `BusServices` | `bus_service` | Service metadata (composite key: ServiceNo + Direction) |

#### Pagination Loop

The fetcher starts at `$skip=0` and increments by 500 per page. Each page response is a JSON object with a `value` array. The loop continues until `value` is empty. A minimum 1-second interval is enforced between requests to respect rate limits.

```
GET {base_url}{endpoint}?$skip=0    -> value: [500 records]
GET {base_url}{endpoint}?$skip=500  -> value: [500 records]
GET {base_url}{endpoint}?$skip=1000 -> value: [237 records]
GET {base_url}{endpoint}?$skip=1500 -> value: []  (stop)
```

PascalCase field names from the API (e.g. `BusStopCode`, `Latitude`, `Longitude`) are preserved in the raw payload and normalized to lowercase by the adapter layer.

### Stream 2: Static GIS Shapefiles (Train Data)

Pre-downloaded ESRI shapefiles from LTA, stored in the repository under `config/geodata_baselines/raw/`.

| Dataset | Source Path | Adapter |
|---------|------------|---------|
| Train Stations (Aug 2025) | `config/geodata_baselines/raw/TrainStation_Aug2025/RapidTransitSystemStation.shp` | `train_station` |
| Train Station Exits (Feb 2025) | `config/geodata_baselines/raw/TrainStationExit_Feb2025/Train_Station_Exit_Layer.shp` | `train_station_exit` |

#### Shapefile Processing

1. **Read**: `pyshp` reads the `.shp`/`.dbf` pair
2. **Reproject**: `pyproj` transforms SVY21 (EPSG:3414) coordinates to WGS84 (EPSG:4326)
3. **Geometry handling**:
   - Polygon shapes: centroid of the first ring is used as representative lat/lon
   - Point shapes: coordinates used directly
4. **Station code enrichment** (train stations only):
   - Deduplicate rows by `stn_nam_de` (averaging lat/lon for multi-polygon stations)
   - Look up station codes from `config/geodata_baselines/station_code_lookup.json`
   - Expand interchange stations into one record per line code (e.g. Dhoby Ghaut yields NS24, NE6, CC1)
   - Lookup coordinates override shapefile centroids when available (higher accuracy)

### Stream 3: Fallback Fixtures (JSON)

Pre-generated JSON files used when the primary source is unavailable.

| Dataset | Fixture Path |
|---------|-------------|
| Bus Stops | `config/geodata_baselines/bus_stops.json` |
| Bus Routes | `config/geodata_baselines/bus_routes.json` |
| Bus Services | `config/geodata_baselines/bus_services.json` |
| Train Stations | `config/geodata_baselines/train_stations.json` |
| Train Station Exits | `config/geodata_baselines/train_station_exits.json` |
| Transit Topology | `config/geodata_baselines/transit_topology.json` |

Fallbacks are defined in `config/geodata_sources.yaml` under each dataset's `fallbacks` list. The loader tries the primary source first and falls through to fixtures on failure.

## Convergence Point

All three streams produce lists of row dicts that pass through dataset-specific adapters (`src/main/geodata/adapters.py`):

- **`TabularAmenityAdapter`** (bus stops, train stations): normalizes identity, name, lat/lon fields and deduplicates by external ID
- **`RelationalTabularAdapter`** (bus routes, bus services): handles composite-key relational records without spatial coordinates
- **`TrainStationExitAdapter`** (train station exits): links exits to parent stations by name

Normalized records are then persisted to the database as part of the geodata amenity layer.

## Configuration

Source policies are declared in `config/geodata_sources.yaml`. Each dataset entry specifies:

- `source_name`: unique identifier
- `adapter`: which adapter class handles normalization
- `extraction_method`: one of `lta_datamall_api`, `shapefile`, `fixture_json`
- `dataset_id` (API sources) or `path` (file sources)
- `fallbacks`: ordered list of alternative sources

## Key Source Files

| File | Purpose |
|------|---------|
| `src/main/geodata/source_config.py` | Fetch functions, shapefile loader, pagination logic |
| `src/main/geodata/adapters.py` | Dataset-specific normalization adapters |
| `config/geodata_sources.yaml` | Source policy declarations |
| `config/geodata_baselines/station_code_lookup.json` | Station name to code mapping for enrichment |
