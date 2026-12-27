# Operator Credentials and Secrets

Property Agent operates as a pure static-map repository with no user accounts, no HTTP secrets
API, and no database-backed secret store. Operator API credentials are required only during
offline official-data refresh and are resolved from environment variables or local env files
via `Settings` (`src/main/config/settings.py`).

Published static sites (`web/`, `build/map-site/`, `Tzeusy/sg-property-map` `gh-pages`) and browser
sessions carry **zero** credentials.

## Active Operator Credentials

| Environment variable | Used by | Fallback when unset |
| --- | --- | --- |
| `URA_API_ACCESS_KEY` | URA private sale & rental transaction sync (`src/main/collectors/ura.py`) | Phase 1 fails fast unless `--allow-stale-ura` is explicitly passed to `scripts/refresh_and_publish.sh` |
| `LTA_DATAMALL_API_KEY` | LTA DataMall bus stops, routes, and services (`src/main/geodata/`) | `geo-baseline-load` records primary failure and falls back to `fixture_json` |
| `DATA_GOV_SG_API_KEY` | HDB and data.gov.sg amenity fetches (optional higher quota) | Anonymous public tier rate limits apply |
| `ONEMAP_EMAIL`, `ONEMAP_PASSWORD` | OneMap address geocoding (`src/main/services/geocoding.py`) | Falls back to Nominatim / town centroid cascade |
| `DATABASE_URL` | Local PostgreSQL connection for ingestion, migrations, and `public-map-export` | Defaults to `postgresql+asyncpg://property_agent:property_agent@localhost:54321/property_agent` |

## Resolution Precedence

`Settings` (`pydantic-settings`) resolves values in this order (highest priority first):

1. Explicit process environment variables (e.g., `DATABASE_URL=... scripts/refresh_and_publish.sh`)
2. Repository-local `.env` (gitignored; never commit)
3. Operator secret file `~/secrets/.{ENVIRONMENT}.env` (where `ENVIRONMENT` defaults to `dev`)

Missing `.env` files are skipped cleanly.

## Mandatory Non-Disclosure Rules (`AGENTS.md`)

- **Never** place API keys, passwords, tokens, or database credentials in LLM prompts, agent
  context, commits, issues, test fixtures, or published static files.
- **Never** print, echo, or log credential values (including `env`, `printenv`, or `cat .env`).
- Reference only environment variable **names** when documenting or diagnosing missing keys.
- Use placeholder strings (`"test-key"`, `"test@example.invalid"`) or boundary mocks in tests.

## Related Documentation

- [Setup Guide](SETUP_GUIDE.md) — local `.env` and PostgreSQL setup
- [Operator Runbook](OPERATOR_RUNBOOK.md) — refresh, export, build, and publish workflow
- [`AGENTS.md`](../AGENTS.md) — mandatory API Key Security policy
