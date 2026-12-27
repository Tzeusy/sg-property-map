# Tze's HouseHunt — Singapore Property Map

Anonymous Singapore housing-price and preference research built from official URA and HDB transaction records, OpenStreetMap building footprints and amenities, and OneMap/LTA transit and school data.

<p align="center">
  <a href="https://tze.how/sg-property-map/">
    <img src="https://img.shields.io/badge/Live_Site-tze.how-0ea5e9?style=for-the-badge" alt="Live Site" />
  </a>
  <a href="https://tze.how/blog/property-hunt">
    <img src="https://img.shields.io/badge/Blog_Post-tze.how-f97316?style=for-the-badge" alt="Blog Post" />
  </a>
  <a href="https://github.com/Tzeusy/sg-property-map/tree/main">
    <img src="https://img.shields.io/badge/Source_Code-main-24292f?style=for-the-badge" alt="Source Code" />
  </a>
</p>

## What is this?

A fast, static, read-only housing research map for Singapore that requires no login, no backend API, and no third-party map tiles:

- **Sale & Rent evidence** — official URA private residential and HDB resale/rental transactions mapped by price per sq ft, typical price/rent, `PSF / lease yr`, 12-month change, gross yield, remaining lease, and station distance
- **Post-filter unit medians** — filtering by floor area recomputes per-building medians across matching unit sizes before applying rent, price, or PSF bounds
- **Island-to-block GPU map** — self-hosted Protomaps/OpenStreetMap vector basemap (PMTiles over HTTP Range requests) with hex aggregations, individual homes, 3D building footprints, MRT/LRT lines, everyday facility overlays, and 1 km `Locate` pins
- **Personal priorities & comparison** — browser-local priorities, saved places, side-by-side home/area comparison, trade-off scatter, CSV export, and pop-out analytical tables
- **Explainable provenance & 22-dataset Data Catalog** — every figure states its period, sample size, source, and caveats; full browsable, searchable, CSV-exportable 22-dataset Data Catalog included

No account is required, and no third-party analytics or tile services are loaded. All analytical datasets are published at build time; personal priorities, shortlists, and comparison context stay in the browser.

## Architecture

```mermaid
flowchart LR
  PG["PostgreSQL + PostGIS\n(URA, HDB, OneMap, LTA, OSM)"] --> Export["public-map-export"]
  Export --> Build["home-products-build\n(columnar revisioned products)"]
  PM["Protomaps Singapore\nPMTiles + fonts"] --> Build
  Build --> Site["Static Vite / MapLibre GL bundle\n(GitHub Pages)"]
```

### Published Data Products

| Product | Purpose |
| --- | --- |
| `home_index` | Startup columnar index of all HDB blocks and private projects (prices, rents, PSF, lease, station distance) |
| `home_footprints` | Matched 3D building footprints and multi-tower footprints loaded on zoom |
| `home_trends`, `home_signals` | Monthly history and place-quality signals loaded lazily on demand |
| `home_transactions` | Sharded per-home Sale and Rent transaction records |
| `home_flat_types`, `home_unit_sale`, `home_unit_rent` | Lazy HDB flat-type and unit-size CSR slices for exact post-filter medians |
| `transit`, `nearby_amenities`, `primary_schools`, `catalog` | MRT/LRT network, everyday amenities, named primary schools, and 22-dataset Data Catalog |

## Tech Stack

- **React 19** + **TypeScript** + **Vite**
- **MapLibre GL JS** + **PMTiles** (self-hosted vector basemap)
- Fully static client-side bundle — zero runtime backend API calls

## Development

This `gh-pages` branch holds the verified static-site release artifact served by GitHub Pages at [tze.how/sg-property-map](https://tze.how/sg-property-map/). Source code, ingestion pipelines, tests, and documentation live on the [`main` branch of `Tzeusy/sg-property-map`](https://github.com/Tzeusy/sg-property-map/tree/main) and are published to `gh-pages` through `scripts/refresh_and_publish.sh`, `scripts/build_map_site.sh`, and `scripts/publish_static_public_to_repo.sh`.

## License

This project is licensed under the [GNU General Public License v3.0](LICENSE).
