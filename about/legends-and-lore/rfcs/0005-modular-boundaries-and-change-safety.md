# RFC 0005: Modular Boundaries and Change Safety

**Status:** Accepted
**Author:** Codex
**Date:** 2026-07-11
**Approval:** Owner Option A signoff recorded 2026-07-15 in the PR and issue audit trail; static-map boundary scope active under Decisions A1 & A2

## Summary

This RFC defines the module boundaries and change-safety contract for Property Agent's static-map architecture: backend application queries (`src/main/application/`), revisioned static dataset export (`src/main/public_export/`), database-free columnar home products (`src/main/home_products/`), the static MapLibre GL + PMTiles web application (`web/`), and local hermetic `agentic-ci` gating (`tools/`, `justfile`).

The `application/`, `public_export/`, `home_products/`, and `web/` boundaries, dependency-direction checks, risk-scaled safety matrix, and acceptance/review gate govern all live modules.

The contract adopts the canonical `th-engineering` engineering bar by reference through `about/craft-and-care/`. Project-specific verification additions in [`testing-and-verification.md`](../../craft-and-care/testing-and-verification.md) and review duties in [`review-and-documentation.md`](../../craft-and-care/review-and-documentation.md) remain mandatory.

## Motivation

Maintaining one coherent static-map research system requires clear ownership and one-way dependencies across four seams:

- `src/main/application/` owns framework-neutral typed read queries over PostgreSQL so `src/main/public_export/` never couples to HTTP adapters or ad hoc ORM queries.
- `src/main/public_export/` separates dataset builders, Pydantic schema-contract validation, build orchestration, and immutable revision storage (`write`, `verify`, `activate`, `rollback`, `prune`).
- `src/main/home_products/` compiles exported JSON/GeoJSON datasets and pinned basemap/font assets offline with zero database or SQLAlchemy dependency.
- `web/src/core/` owns pure state, URL address encoding, search, filtering, and evidence rules with zero React, MapLibre, or DOM imports, cleanly separated from `web/src/map/`, `web/src/ui/`, and `web/src/agent/`.

This work implements [`vision.md`](../../heart-and-soul/vision.md) (one shared analytical fact model, reproducible analysis, visible failure, and spec-driven change), [`RFC 0001`](0001-system-runtime-topology.md), [`RFC 0003`](0003-static-public-publication-contract.md), and [`about/lay-and-land/`](../../lay-and-land/README.md).

## Design

### 1. Contract vocabulary

- **Domain state**: research state held in `web/src/core/` (Sale/Rent context, measure, filters, sort order, year, priorities, selection, comparison, colour tuning, and viewport).
- **Application query**: a framework-neutral, typed backend operation in `src/main/application/` that reads durable PostgreSQL facts under a caller-owned `AsyncSession`.
- **Dataset builder**: an operation in `src/main/public_export/` that constructs and contract-validates one static dataset payload without activating a revision.
- **Publication store**: immutable revision storage operations (`write`, `verify`, `activate`, `rollback`, `prune`) decoupled from query and dataset-building logic.
- **Home-product compiler**: a database-free module in `src/main/home_products/` turning verified exports and pinned map assets into columnar static products.
- **Stable interface**: the smallest typed surface depended on by a neighboring module; retired same-repository compatibility paths are removed once callers migrate.

### 2. Current and target dependency arrows

Arrows point from the source module to the module or interface it imports or calls. Both Python AST import scans (`tools/ci_lib.py:check_module_dependency_direction`) and `web/eslint.config.js` enforce these arrows inside the hermetic gate.

```mermaid
flowchart LR
    WebUI["web/src/ui/ & web/src/map/ & web/src/agent/"] --> WebCore["web/src/core/ (pure TS)"]
    HomeProducts["src/main/home_products/ (DB-free)"] --> ExportArtifacts["Verified public_export artifacts + pinned assets"]
    Publish["src/main/public_export/ build orchestration"] --> Builders["Dataset builders & Pydantic contracts"]
    Publish --> Store["Publication revision store"]
    Builders --> Queries["src/main/application/ typed queries"]
    Verifier["src/main/public_export/verify.py"] --> Queries
    Queries --> Domain["src/main/models/, db/, services/"]
    Collectors["src/main/collectors/ & geodata/"] --> Domain
```

Forbidden dependency arrows:

- `web/src/core/` importing `react`, `react-dom`, `maplibre-gl`, or `web/src/{ui,map,agent}/`;
- `src/main/home_products/` importing `sqlalchemy`, `fastapi`, `main.db`, or any database/HTTP runtime module;
- `src/main/public_export/` importing retired HTTP route modules;
- `src/main/services/` importing `public_export` or `home_products`;
- `web/` falling back to any private or external runtime HTTP API when static assets or products are unavailable.

### 3. Static map application boundary (`web/`)

| Boundary | Owns | Must not own |
| --- | --- | --- |
| `web/src/core/` | State model, URL address encode/decode, localStorage carry-over, search, filtering, evidence calculations, product loaders | React components, MapLibre instances, DOM access |
| `web/src/map/` | MapLibre GL style, PMTiles vector basemap, 3D building footprints, hex/point layers, colour-state transitions | Data calculation rules or persistence state |
| `web/src/ui/` | Explore panel, Home panel, Compare view, Data Catalog, responsive mobile sheet, keyboard/ARIA interactions | Direct map-layer mutations or hidden network fetches |
| `web/src/agent/` | Read-only `window.propertyMap` report, `drawn()` inspection, and settling signals | Private state disclosure or actions unavailable to visitors |

### 4. Offline home-product and asset boundary (`src/main/home_products/`)

`src/main/home_products/` operates strictly offline from exported datasets and hash-pinned Protomaps/OSM basemap and font files (`build/map-assets/assets.json`):

- builds `home_index`, `home_signals`, `home_trends`, sharded `home_transactions`, `home_footprints`, and catalog tables under one immutable revision;
- verifies figure-to-transaction parity, unlinked transaction counts, location verification counts, and amenity shrinkage limits before manifest activation;
- verifies assembled site files via `uv run map-site-check` independently of `scripts/build_map_site.sh`.

### 5. Backend application-query boundary

Application queries in `src/main/application/` are the typed read seam between PostgreSQL domain services and `src/main/public_export/`:

- accept explicit typed parameters with concrete defaults (no HTTP framework sentinels);
- accept a caller-owned `AsyncSession` without hidden transaction commits;
- return deterministic, ordered, framework-neutral result types;
- remain independently testable against isolated per-run PostgreSQL test databases.

### 6. Public-export build and storage boundary

The `src/main/public_export/` subsystem separates four roles:

1. **Dataset builders** call `src/main/application/` queries and construct one contract-declared payload.
2. **Contract validation** validates payload identity, schema version, and `static_export_contract_snapshot.json` parity before storage promotion.
3. **Build orchestration** gathers declared dataset outputs under one revision context and assembles a candidate manifest.
4. **Publication store** writes immutable revision artifacts, verifies path/hash/byte integrity, atomically activates the manifest, retains rollback targets, and prunes only unprotected revisions.

A partial build, failed builder, contract mismatch, or integrity failure leaves the active manifest unchanged (RFC 0003).

### 7. Stable interface and ownership rules

Every boundary has one owning module, a minimal public export surface, and deterministic contract tests at the seam. Changes are classified as:

- **behavior preserving**: internal restructuring with identical observable contracts;
- **contract extending**: additive fields, measures, or datasets ignored safely by existing consumers, backed by an OpenSpec delta where observable;
- **contract changing**: changes to defaults, ordering, URL encoding, artifact schemas, budgets, or user-visible semantics — requiring an explicit OpenSpec update and review.

| Contract | Owner | Required co-review |
| --- | --- | --- |
| `web/src/core/` state, URL encoding, and evidence rules | Web core owner | UX/accessibility reviewer for user-visible changes |
| `web/src/{map,ui,agent}/` and `web/tools/` | Property map owner | Performance/budget reviewer for startup or rendering changes |
| `src/main/home_products/` columnar products and assets | Home-products owner | Web consumer and publication owner |
| `src/main/application/` and `src/main/services/` | Backend analytical owner | Public-export owner |
| `src/main/public_export/` contracts and revision store | Public-export owner | Operator/release owner |
| `tools/`, `justfile`, and `scripts/` quality gates | Engineering-quality owner | Affected subsystem owner |

### 8. Observability contract

- Export builds and home-product compilations log structured context (revision ID, dataset/product key, row/byte counts, hashes, parity outcomes, and failure stage).
- `web/src/agent/` exposes `status` (`working`, `settled`, `degraded`, `failed`), active revision, visible messages, and deterministic work counts without leaking private saved-place coordinates.
- Secrets, raw credentials, and private visitor places never enter logs, diagnostics, fixtures, artifacts, or agent context.
- Hardware timing benchmarks (`web/tools/bench.mjs`) run explicitly outside the hermetic gate; unit and gate tests never use wall-clock assertions.

### 9. Change-safety matrix

`Required` means the gate must pass. `Conditional` means run it when touched behavior crosses that seam and record why otherwise. `N/A` requires an explicit rationale.

| Change class | Unit | Integration | Browser / Journeys | Export / Product / Budgets | Spec / Shape |
| --- | --- | --- | --- | --- | --- |
| `web/src/core/` state, evidence, or URL contract | Required (`web/test/`) | Required (core + synthetic city) | Required (`web/journeys/`) | Required (`budgets.mjs`, `trace.mjs`) | Governing `property-map-*` specs validated |
| `web/src/{map,ui,agent}/` presentation or interaction | Required (`web/test/`) | Conditional (core seam) | Required (`web/journeys/` desktop + phone + accessibility) | Required (`budgets.mjs`) | Governing `property-map-*` specs validated |
| `src/main/home_products/` compiler or map assets | Required (`test_home_products.py`, `test_map_assets.py`) | Required (synthetic city + compatibility baseline) | Required (`web/journeys/` via `just gate`) | Required (`budgets.mjs`, `map-site-check`, `check_compat.py`) | `property-map-data-products` spec strict |
| `src/main/application/`, `services/`, `models/`, `alembic/` | Required (`src/test/`) | Required (isolated PostgreSQL DB + Alembic) | Conditional if exported figures change | Required for published datasets (`public-map-verify`) | `data-model` / `transaction-data` / `neighborhood-scoring` specs validated |
| `src/main/public_export/` builders, contracts, or store | Required (`src/test/`) | Required (PostgreSQL export + store atomicity/rollback) | Conditional when `home_products` consumes changed fields | Required (`check_static_export_contract_governance.py`, `public-map-verify`) | Static export & publication-store specs strict |
| `src/main/collectors/` or `src/main/geodata/` | Required (rate, retry, cooldown, schema drift) | Required (DB persistence + fallback) | N/A unless geodata schema changes | Conditional (`geo-baseline-load`, `home-products-build`) | `data-sources` / `geodata-operations` / `lta-datamall-ingestion` + PR source-safety note |
| `tools/`, `justfile`, `scripts/`, CI policy | Required (`test_agentic_ci_*.py`, `test_ci_quality_gates.py`, `test_supply_chain_policy.py`) | Required (`just gate` full run) | Required (synthetic-city journeys inside `just gate`) | Required (`just stage`, `just package`, `just verify-release`) | `agentic-ci` / `agentic-landing` specs strict + independent review |
| Doctrine, RFC, OpenSpec, or doc-only change | N/A | N/A | N/A unless changing normative test traces | N/A | Required: `openspec validate --all --strict`, `spec_trace_check.py --strict`, `check_project_shape.py`, `check_documentation_integrity`, `shape-scan.sh` |

Tests assert externally meaningful behavior from deterministic fixtures with zero skips, `xfail` masks, retry wrappers, fixed ports, or wall-clock thresholds.

### 10. Behavior-preserving migration slices

Substantial cross-boundary refactors land in independently reviewable, releasable slices:

| Order | Slice | Preservation proof | Rollback |
| ---: | --- | --- | --- |
| 0 | Pin golden contracts, compatibility baselines (`compatibility/`), and dependency-direction scans | Existing suites pass on baseline | Remove newly added inventory artifacts only |
| 1 | Isolate `src/main/application/` typed queries and neutral schemas | PostgreSQL query outputs are semantically equivalent | Revert affected query module |
| 2 | Keep `src/main/public_export/` builders, contract snapshots, and revision store separated | Contract governance, store atomicity, and parity tests pass | Revert builder or store slice without editing active manifest |
| 3 | Evolve `src/main/home_products/` and `web/src/core/` behind versioned columnar product contracts | `test_home_products.py`, `check_compat.py`, `web/test/`, `budgets.mjs`, and `web/journeys/` pass | Revert slice while retaining prior data revision for open sessions |
| 4 | Reconcile repository-wide invariants through `just gate` and cold `tools/watch-main` | Full offline hermetic gate, local staging replay, and receipt verification pass | Revert smallest failing slice; never weaken fixtures, budgets, or specs |

### 11. Serialized change areas

Changes touching shared contracts must serialize through `main` (merge, rebase, rerun union gates) rather than landing concurrently on divergent assumptions:

- `src/main/public_export/` schema contracts (`static_export_contract_snapshot.json`) and `src/main/home_products/` input readers;
- `web/src/core/` URL state/carry-over schema and `web/requirements.json` / `web/budgets.json`;
- `tools/`, `justfile`, `tools/host-tools.json`, and `openspec/specs/agentic-ci/spec.md`;
- overlapping OpenSpec capabilities or `docs/openspec/requirement-id-migration.md` baseline edits.

### 12. Behavioral authority

Observable behavior is governed by `openspec/specs/` and active `openspec/changes/`, including:

- `openspec/specs/property-map-explorer/spec.md`
- `openspec/specs/property-map-data-products/spec.md`
- `openspec/specs/property-map-data-catalog/spec.md`
- `openspec/specs/property-map-responsiveness/spec.md`
- `openspec/specs/property-map-agent-interface/spec.md`
- `openspec/specs/agentic-landing/spec.md`
- `openspec/specs/agentic-ci/spec.md`
- `openspec/specs/static-map-publish/spec.md`
- `openspec/specs/static-public-publication-store/spec.md`
- `openspec/specs/static-export-contract-governance/spec.md`
- `openspec/specs/data-model/spec.md`
- `openspec/specs/transaction-data/spec.md`

### 13. Acceptance and review gate

High-risk changes (tooling, specs, doctrine, database schema, collectors, export contracts, lockfiles, and build config) cannot bypass review:

1. `scripts/check_project_shape.py` and `check_documentation_integrity` pass with zero broken links or anchors;
2. `openspec validate --all --strict` passes with zero failures;
3. `scripts/spec_trace_check.py . --strict` passes with zero errors and zero warnings;
4. `just gate` (`tools/gate`) passes offline on the exact committed candidate tree;
5. an independent reviewer verifies boundaries, contracts, tests, and governance trailers (`Review:`, `Scope-Review:`, `Removes-Requirements:`) against the exact candidate head;
6. any edit after review invalidates prior signoff and requires verification of the new exact head.

## Integration

This RFC extends [`RFC 0001`](0001-system-runtime-topology.md) and [`RFC 0003`](0003-static-public-publication-contract.md), aligns with [`about/lay-and-land/`](../../lay-and-land/README.md), and anchors [`about/craft-and-care/`](../../craft-and-care/README.md) and `openspec/specs/agentic-ci/spec.md`.

## Alternatives Considered

### Preserving unused compatibility adapters across retired internal boundaries

Rejected. Retaining obsolete internal adapters after callers migrate adds dead code, security surface, and gate drag without serving any live consumer.

### Treating unit tests as sufficient across offline build and static-consumer seams

Rejected. Schema drift, payload bloat, dependency-direction violations, and broken map journeys cross Python, TypeScript, and browser boundaries and require offline hermetic integration, journey, budget, and compatibility gates.

## V1 Scope

In scope:

- enforced dependency arrows across `web/src/core/`, `src/main/home_products/`, `src/main/public_export/`, and `src/main/application/`;
- risk-scaled change-safety matrix and offline hermetic `agentic-ci` gates;
- governance trailer validation and independent review for high-risk changes.

Out of scope:

- microservice or live-API architecture;
- weakening budgets, skipping tests, or preserving retired internal compatibility wrappers.
