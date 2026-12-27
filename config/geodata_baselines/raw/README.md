# Raw Geodata Reference Material

This directory contains raw authoritative source shapefiles and other baseline data used for geodata ingestion.

## Contents

### LTA DataMall Shapefiles

These are point and line shapefiles sourced from the LTA (Land Transport Authority) DataMall, representing Singapore's rapid transit system infrastructure.

#### TrainStation_Aug2025

**Source**: [LTA DataMall — Train Station Point Shapefile](https://www.mytransport.sg/content/mytransport/home/datasets.html)

**Description**: Point shapefile of rapid transit system stations (MRT/LRT lines in Singapore)

**Downloaded**: August 2025

**Format**: ESRI Shapefile (.shp, .shx, .dbf, .prj, .cpg, .sbn, .sbx, .lyr, .shp.xml)

**Layer Name**: RapidTransitSystemStation

**Key Fields**:
- `stn_code` — Station code (e.g., "NS1", "EW1", "DT17")
- `stn_name` — Station name
- `stn_line` — Line designation
- `lifecycle_state` — Station status (operational, planned, closed)

#### TrainStationExit_Feb2025

**Source**: [LTA DataMall — Train Station Exit Point Shapefile](https://www.mytransport.sg/content/mytransport/home/datasets.html)

**Description**: Point shapefile of train station exits and entry points

**Downloaded**: February 2025

**Format**: ESRI Shapefile (.shp, .shx, .dbf, .prj, .cpg, .sbn, .sbx, .shp.xml)

**Layer Name**: Train_Station_Exit_Layer

**Key Fields**:
- Station and exit identifiers
- Exit names and locations
- Accessibility information

## Usage

These shapefiles are ingested during the baseline geodata ingestion pipeline (`src/main/geodata/baseline_ingestion.py`) and converted to canonical JSON representations stored in the parent directory (`config/geodata_baselines/`).

The data pipeline transforms raw shapefiles into normalized JSON arrays (e.g., `train_stations.json`), which serve as the primary source for geodata publication and amenity seeding in the canonical database layer.

## Updates

To refresh with newer LTA DataMall releases:
1. Download the latest shapefile from the [LTA DataMall](https://www.mytransport.sg/content/mytransport/home/datasets.html)
2. Extract to a new versioned directory (e.g., `TrainStation_Aug2026/`)
3. Update ingestion pipeline configuration to reference the new directory
4. Re-run baseline ingestion to publish updated canonical data
