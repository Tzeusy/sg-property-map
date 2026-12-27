# Data Source Ingestion Documentation

This directory documents the official government and open-data sources consumed by the
Property Agent offline pipeline, including dataset IDs, API details, collection strategies,
and ingestion flow diagrams.

## Government Transaction Data

| Source | Strategy | Rate Limit | Doc |
|--------|----------|-----------|-----|
| [URA API](./ura.md) | HTTP (REST API) | 120 RPM | Sale & rental transactions |
| [HDB (data.gov.sg)](./hdb.md) | HTTP (CKAN API) | 24 RPM | HDB rental & resale records |

## Amenity & Infrastructure Data

| Source | Strategy | Rate Limit | Doc |
|--------|----------|-----------|-----|
| [LTA DataMall](./lta.md) | HTTP (OData API) + Shapefiles | 1 req/sec | Bus stops, routes, services, MRT stations |
| [Amenities (data.gov.sg + Wikipedia + OSM)](./amenities.md) | HTTP (CKAN API) + MediaWiki API + `basemap_places` | 24 RPM | Hawkers, schools, parks, supermarkets, malls, hospitals, sports, police |

## Geocoding

| Source | Strategy | Rate Limit | Doc |
|--------|----------|-----------|-----|
| [Geocoding (OneMap + Nominatim)](./geocoding.md) | 4-tier cascade | 200 RPM / 1 req/sec | Address-to-coordinate resolution |

## Dataset ID Quick Reference

### data.gov.sg

| Dataset | ID |
|---------|----|
| HDB Rental | `d_c9f57187485a850908655db0e8cfe651` |
| HDB Resale | `d_8b84c4ee58e3cfc0ece0d773c8ca6abc` |
| Hawker Centres | `d_4a086da0a5553be1d89383cd90d07ecd` |
| Supermarkets | OpenStreetMap via pinned map basemap (`basemap_places`) |
| Sports Facilities | `d_2cfb0867cdeb2b7303068995699dc33b` |
| Schools (MOE) | `d_688b934f82c1059ed0a6993d2a829089` |
| Preschools (ECDA) | `d_61eefab99958fd70e6aab17320a71f1c` |
| Childcare (ECDA) | `d_5d668e3f544335f8028f546827b773b4` |
| Parks | OpenStreetMap via pinned map basemap (`basemap_places`) |
| Police Stations | `d_83525629a0051cffb0d3979b1cbfea96` |

### URA

| Dataset | Service Name |
|---------|-------------|
| Sale Transactions | `PMI_Resi_Transaction` (4 batches) |
| Rental Transactions | `PMI_Resi_Rental` (quarterly) |

### LTA DataMall

| Dataset | Endpoint |
|---------|----------|
| Bus Stops | `BusStops` |
| Bus Routes | `BusRoutes` |
| Bus Services | `BusServices` |

## Diagrams

Flow diagrams are authored and committed as `.excalidraw` JSON source files alongside each
guide (open in [Excalidraw](https://excalidraw.com/) to inspect or export).
