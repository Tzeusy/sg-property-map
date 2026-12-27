# Deployment Topology

This map specifies local runtimes, offline build workflows, and GitHub Pages publication boundaries under
[`RFC 0001`](../legends-and-lore/rfcs/0001-system-runtime-topology.md) and
[`RFC 0003`](../legends-and-lore/rfcs/0003-static-public-publication-contract.md).

## Local Development and Offline Data Operations

- **PostgreSQL + PostGIS + pgvector**: started via [`docker-compose.yml`](../../docker-compose.yml) (`postgres`, port `54321`) built from [`docker/postgres/Dockerfile`](../../docker/postgres/Dockerfile). It is the sole stateful runtime dependency.
- **Offline data & build CLIs** (`pyproject.toml` `[project.scripts]`):
  - `uv run geo-baseline-load` — official and open-data geodata baseline refresh
  - `uv run public-map-export` — PostgreSQL to revisioned `build/static-public-map/` dataset export
  - `uv run public-map-verify` — static-export contract and parity verification
  - `uv run map-assets-refresh` — hash-pinned Protomaps basemap and font asset refresh into `build/map-assets/`
  - `uv run home-products-build` — database-free columnar home-product compilation
  - `uv run map-site-check` — pre-publish verification of an assembled site in `build/map-site/`
- **Local map development**: `npm --prefix web run city` builds synthetic city data, and `npm --prefix web run dev` runs Vite against a local `web/public/homes/` link.
- **Local `agentic-ci` tooling**: `just gate` (`tools/gate`), `just land` (`tools/land`), and `tools/watch-main` execute offline in an isolated `bwrap` sandbox; supplemental PostgreSQL gates (`scripts/run_local_quality_gates.py`) use ephemeral per-run databases (`test_property_agent_<head>_<run-id>`) and never mutate the development database.

## Static Public Release Shape

`main` is **not production-sensitive**: landing code to `main` deploys nothing. Public site
publication is a separate explicit operator command pushing verified static artifacts to the
`gh-pages` branch of `Tzeusy/sg-property-map` (GitHub Pages at `https://tze.how/sg-property-map/`):

- [`scripts/refresh_and_publish.sh`](../../scripts/refresh_and_publish.sh) runs the full five-phase pipeline: (1) URA/HDB transaction ingestion, (2) basemap/font refresh + geodata ingestion, (3) staged `public-map-export` into `build/static-public-map/`, (4) `scripts/build_map_site.sh` assembly + budget checks into `build/map-site/`, and (5) `uv run map-site-check` + push via [`scripts/publish_static_public_to_repo.sh`](../../scripts/publish_static_public_to_repo.sh) `--site build/map-site` to `gh-pages`. Passing `--dry-run` stops after `map-site-check` without pushing.
- [`scripts/publish_static_public_to_repo.sh`](../../scripts/publish_static_public_to_repo.sh) validates a prebuilt `build/map-site/` directory with `uv run --frozen map-site-check` (no database required) and pushes the bundle plus `static-public/README.md`, root `LICENSE`, and `.nojekyll` to `Tzeusy/sg-property-map` (`gh-pages`).
- Rollback reverts the last commit on the `gh-pages` branch of `Tzeusy/sg-property-map` or activates the previous verified export revision (`uv run public-map-export --rollback`).

## Operational Ownership Summary

| Component | Owns |
| --- | --- |
| `docker-compose.yml` (`postgres`) | Durable local PostgreSQL + PostGIS + pgvector analytical database |
| `scripts/refresh_and_publish.sh` & `scripts/build_map_site.sh` | Operator-triggered offline ingestion, export, asset refresh, site assembly, and verification |
| `scripts/publish_static_public_to_repo.sh` | Final `map-site-check` verification and push to `Tzeusy/sg-property-map` (`gh-pages`) |
| `tools/` + `justfile` (`agentic-ci`) | Local hermetic merge gate, trailer-enforced landing, staging replay, packaging, and cold `watch-main` second look |
| GitHub Pages (`Tzeusy/sg-property-map` `gh-pages`) | Anonymous static Sale/Rent research map (`web/` + `homes/`) |

Anonymous priorities, saved places, comparison context, and shareable views are owned by the
visitor's browser and require no deployed stateful service. See
[`about/craft-and-care/testing-and-verification.md`](../craft-and-care/testing-and-verification.md)
for risk-scaled verification requirements.
