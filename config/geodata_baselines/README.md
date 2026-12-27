# Geodata Baselines

This directory contains canonical baseline geodata fixtures and reference materials used for amenity seeding and transit topology publication.

## Directory Structure

### JSON Fixtures (Parent Level)

These are canonical JSON representations of amenity and transit data, normalized and extracted from authoritative sources. They serve as the primary ingestion input for the baseline geodata pipeline.

- `train_stations.json` — Rapid transit system stations (from LTA DataMall shapefiles)
- `bus_stops.json` — Bus stop locations (from LTA DataMall)
- `hawker_centres.json` — Licensed hawker centre locations (from data.gov.sg)
- `shopping_malls.json` — Shopping mall fallback fixture (used when OneMap Themes API is unavailable)
- `shopping_mall_location_overrides.yaml` — Legacy hardcoded Wikipedia shopping-mall name-to-coordinate overrides for ambiguous geocodes
- `shopping_mall_location_overrides.json` — Active overlay layer for Wikipedia shopping-mall geolocation overrides (applied after YAML so JSON keys take precedence)
- `supermarkets.json` — Supermarket locations (from data.gov.sg)
- `transit_topology.json` — Rail line segments and topology (derived from station data)

### raw/ Subdirectory

The `raw/` subdirectory contains authoritative raw source files (shapefiles, etc.) downloaded directly from government data sources. These are used as reference material and for archive/audit purposes.

See `raw/README.md` for detailed information on source provenance, download dates, and data dictionary.

## Ingestion Pipeline

The baseline geodata ingestion pipeline (`src/main/geodata/baseline_ingestion.py`):

1. Loads source policies from `config/geodata_sources.yaml`
2. For each dataset, fetches/loads payload from primary or fallback sources
3. Parses and validates against dataset adapters
4. Computes fingerprints for change detection
5. Publishes normalized payloads to the database as `GeoSourceSnapshot` records

The canonical publication pipeline (`src/main/geodata/publication.py`) then:
1. Loads published snapshots from the database
2. Reconciles against prior versions (temporal versioning)
3. Publishes to canonical amenity and rail tables with effective date ranges

## Configuration

Source policies and extraction methods are defined in `config/geodata_sources.yaml`.

## Updates and Maintenance

When updating baseline data:
1. Place raw source files in `raw/` with a version marker (e.g., date)
2. Extract/normalize to JSON and place in parent directory
3. Update `geodata_sources.yaml` if paths change
4. Run `uv run geo-baseline-load --dataset all` to trigger baseline ingestion and publication
5. Verify in database: `select count(*) from amenity where facility_type_code = 'train_station';`
