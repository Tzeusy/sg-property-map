# AGENTS.md

## Repository Overview

Property Agent (`Tzeusy/sg-property-map`) is a pure static-map Singapore housing-price and
preference research system backed by PostgreSQL (PostGIS + pgvector) as its offline analytical
system of record. Official URA, HDB, OneMap, LTA DataMall, data.gov.sg, and
OpenStreetMap/Protomaps inputs flow through
`src/main/{collectors,geodata,services,application,public_export,home_products}/` into the
verified static MapLibre GL + PMTiles application in `web/`, published from `main` to the
`gh-pages` branch of `Tzeusy/sg-property-map` (`https://tze.how/sg-property-map/`). All
priorities, saved places, and comparison state stay browser-local with zero backend API server,
user accounts, or runtime credentials.

## Project Knowledge (`doctrine` Superskill)

Load only the pillar relevant to your task through the `doctrine` superskill router
(`.claude/skills/doctrine/SKILL.md`, mirrored to `.codex/skills/doctrine` and
`.gemini/skills/doctrine`):

- `heart-and-soul` (`about/heart-and-soul/`) — thesis, non-goals, V1 boundary, constitutional rules
- `legends-and-lore` (`about/legends-and-lore/`) — accepted RFCs (`0001`–`0003`, `0005`)
- `spec-and-spine` (`openspec/`) — capability specs and active deltas
- `lay-and-land` (`about/lay-and-land/`) — component, data-flow, deployment, dependency, integration maps
- `craft-and-care` (`about/craft-and-care/`) — project-specific quality, `agentic-ci`, and review additions

## Coding Standards

- **Python**: 3.12; `uv` for deps, `ruff` for linting, `ty` for type analysis, Pydantic for schemas.
- **Database**: PostgreSQL-first via SQLAlchemy async + `asyncpg` + explicit Alembic migrations.
  Never reintroduce `Base.metadata.create_all()` fallbacks or SQLite runtime paths.
- **Static map (`web/`)**: React 19 + TypeScript + Vite + MapLibre GL + PMTiles (`web/src/core/`
  stays pure with zero React/MapLibre/DOM imports; `src/main/home_products/` stays DB-free).
- **Runtime topology (RFC 0001)**: PostgreSQL runs locally via `docker-compose.yml` for offline
  ingestion and export; there is no live HTTP API server, scheduler process, bot, or Kubernetes cluster.
- **Feature improvements**: favor readability, explicit boundaries, and greenfield clarity over
  backward-compatibility cruft for retired internal paths.

## Local Quality Gates & `agentic-ci` — MANDATORY

- `main` is **not production-sensitive**: landing commits deploys nothing. Public site release
  to the `gh-pages` branch of `Tzeusy/sg-property-map` is a separate explicit operator command
  (`scripts/refresh_and_publish.sh`).
- **One hermetic gate**: `just gate` (`tools/gate`) and exact-head
  `scripts/run_local_quality_gates.py` are the authoritative local merge gates (plus
  `npm --prefix web run gate` for `web/` changes). Run from a clean committed worktree.
- **One landing route**: `just land` (`tools/land`) rebases, runs the hermetic gate, attaches
  required governance trailers (`Review: ...`), and advances `main`. Local landing defends
  against accident, not tampering; independent cold `tools/watch-main` provides the second look.
- **Review and approval**: a green local gate does not replace risk-matched independent
  exact-head review (required for high-risk tooling, spec, or contract changes) or explicit
  human approval for destructive or production-publication actions.
- **GitHub Actions is manual and advisory**: pending, failed, skipped, unavailable, billing,
  queue, or capacity state is never a merge blocker. Do not create or retain blocker issues for
  GitHub Actions capacity; block only on missing, stale, or failed local evidence or review.
- See `docs/CI_QUALITY_GATES.md` and `about/craft-and-care/testing-and-verification.md`.

## API Key Security — MANDATORY

**NEVER pass API keys, tokens, or secrets into LLM prompts, model conversations, or agent context.**
This is a hard rule with zero exceptions.

- **Do NOT** read, print, log, echo, or interpolate values of secret environment variables
  (e.g. `URA_API_ACCESS_KEY`, `LTA_DATAMALL_API_KEY`, `DATA_GOV_SG_API_KEY`, `ONEMAP_EMAIL`,
  `ONEMAP_PASSWORD`, any `*_SECRET`, any `*_TOKEN`).
- **Do NOT** run `cat`, `echo`, `env`, `printenv`, or similar commands to expose secret values,
  and never include secret values in tool calls, commits, issues, static artifacts, or output.
- **Do NOT** embed real keys in code, configs, tests, or fixtures; use placeholders
  (`"test-key"`, `"sk-fake"`) or boundary mocks.
- **Safe**: reference env variable *names* (`os.environ["URA_API_ACCESS_KEY"]`), configure `.env`
  loading, or run commands that consume keys internally (`uv run pytest`, `uv run geo-baseline-load`).
- If a command fails for a missing key, report only the variable *name*.

## Scraping Safety and Anti-Block Guardrails — MANDATORY

Treat source protections as hard constraints; default to safer/lower rates when unclear.

- **Per-host rate limits**: never exceed source-specific limits; otherwise cap at `<= 0.5 req/sec`
  for HTML scraping and `<= 1 req/sec` for documented APIs, with per-host concurrency `<= 2`.
- **Bounded retries**: retry only transient failures (`408`, `429`, `5xx`, timeouts, resets)
  with jittered exponential backoff (`base >= 1s`, `2x`, cap `60s`, max `5` attempts). Never
  retry non-transient `4xx`. Repeated `429`/`403` must trigger host cooldown/circuit-breaker.
- **Bulk + cache**: prefer bulk/snapshot pulls with local diffing over per-record polling;
  reuse shared fetches; cache low-churn lookups in PostgreSQL with TTL and conditional
  requests (`ETag`/`If-Modified-Since`); stagger/jitter schedules.
- **Fail safe**: throttle down and warn on blocking rather than increasing retries. Any PR
  touching collectors, retries, or refresh scheduling must include a rate-limit, retry, and cache note.

## Issue Tracking

Track work in GitHub Issues on `Tzeusy/sg-property-map` (or an optional local gitignored
`.beads/` workspace if using `bd` locally) — do not commit markdown TODO lists or `.beads/`
state into the repository.

## Landing the Plane (Session Completion)

Unless explicitly instructed not to push (for example, an isolated subagent slice), work is
not complete until committed, verified, and landed/pushed:

1. Record any remaining follow-up work in an issue tracker (never as stray TODO files).
2. Run required local quality gates (`just gate` / `scripts/run_local_quality_gates.py`).
3. Land or push cleanly (`just land`, or `git pull --rebase && git push`) and confirm
   `git status` is clean and up to date with `origin`.
4. Clear stray stashes and hand off concrete verification evidence.
