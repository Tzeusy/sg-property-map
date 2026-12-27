# Property map

The public map of Singapore home prices and rents. Static files only: no server, database or key at run time.
Behaviour is specified in `openspec/specs/` (`property-map-explorer`, `property-map-data-products`, `property-map-data-catalog`, `property-map-responsiveness`, `property-map-agent-interface`, and `agentic-landing`).

## Run it

```bash
npm ci
npm run city      # builds the synthetic city (needs `uv sync` in the repository root)
npm run build
npm run probe     # opens the build, waits for it to settle, writes result.json and a screenshot
```

For development, `npm run dev` needs a data build at `public/homes/`; link one there and do not commit it.

## Layout

| Path | Holds |
|---|---|
| `src/core/` | State, address, evidence rules, search, loading. No React, map or page code; lint enforces it. |
| `src/map/` | The map. Homes keep fixed shapes; an action changes only their colour state. |
| `src/ui/` | Panels, comparison and catalog |
| `src/agent/` | The read-only report on `window.propertyMap` |
| `fixtures/city/` | Raw input for the synthetic city; `src/main/home_products/` turns it into products |
| `journeys/` | Browser journeys over the city |
| `tools/` | Probe, journeys, benchmark, size limits, gate and landing |

## Check a change

An agent can operate the page without reading pixels:

```bash
npm run probe -- --at '?by=yld' --do 'click:button:Rent' --expect 'state.ctx=rent' --expect 'status=settled'
npm run probe -- --help
```

`window.propertyMap.whenSettled()` resolves when the panel and map both show the latest action.
`report()` says what is on screen, and `drawn()` lists what the map actually drew.

- `npm run gate` judges a commit from its own files, offline. A tree that fails once cannot pass by rerunning.
- `npm run land` rebases, gates and, only when `landing.json` on the landing branch says `enabled`, pushes. It never publishes.
- `npm run bench -- --data DIR` times the production build. It needs a real graphics card and is not part of the gate.

Every mandatory requirement needs a test naming its ID, or an entry in `requirements.json`.

## Build the site

```bash
uv run map-assets-refresh --out ../build/map-assets   # basemap and fonts, only what changed; --build YYYYMMDD pins one
../scripts/build_map_site.sh --source <export> --base /sg-property-map/
uv run map-site-check ../build/map-site --base /sg-property-map/
npm run bench -- --data ../build/map-site/homes
npm run journeys -- --url https://example.invalid/   # the public subset, against a served copy
```

`build/map-assets/assets.json` records where the basemap and fonts came from, with their hashes; the build refuses files that differ from it. Font and tool versions are pinned in `src/main/home_products/assets.py`.

`scripts/refresh_and_publish.sh` runs data refresh, asset refresh, export, site build, `map-site-check`, and publication to the `gh-pages` branch of `Tzeusy/sg-property-map`; passing `--dry-run` verifies `build/map-site` without pushing.
