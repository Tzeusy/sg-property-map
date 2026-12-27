# Testing and Verification

Verification follows the canonical `/th-engineering` risk-scaled bar plus Property Agent's
`agentic-ci` gate, landing, and test-integrity standards (anchored by
[`RFC 0005`](../legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md)).

## One Hermetic Gate and One Landing Route

- **Merge authority (`just gate` / `tools/gate`)**: one local hermetic gate is the sole merge
  authority, subsuming the exact-head checks in [`scripts/run_local_quality_gates.py`](../../scripts/run_local_quality_gates.py)
  ([`docs/CI_QUALITY_GATES.md`](../../docs/CI_QUALITY_GATES.md)) and the static map gate
  (`npm --prefix web run gate`). There is no skip flag.
- **Landing route (`just land` / `tools/land`)**: one local landing command rebases onto
  `main`, runs the hermetic gate on the exact candidate head, enforces required governance
  trailers, and advances `main`.
- **Threat model and second look**: local landing defends against accident, not deliberate
  tampering. An independent cold watcher (`tools/watch-main`) re-verifies `main` from a clean
  environment as the post-landing second look.
- **GitHub Actions is advisory only**: `.github/workflows/ci.yml` is a manual self-hosted
  mirror; pending, failed, skipped, queue, or capacity state is never a merge blocker.

## Test-Suite Integrity

- **No hidden weaknesses**: no skipped tests (`pytest.mark.skip`, `it.skip`), no `xfail`
  hiding regressions, no automatic test retries masking flakiness, and no unregistered test
  suites outside the gate.
- **Strict summary cross-check**: gate wrappers verify that runner exit codes and reported
  pass/fail/skip counts match the executed suite; zero-test runs fail closed.
- **Concurrency safety**: tests must be safe under parallel agent worktrees using isolated
  per-run databases (`test_property_agent_<head>_<run-id>`), ephemeral ports, and isolated
  temporary directories. Never share fixed ports or mutate the development database.
- **No wall-clock assertions inside the gate**: gate tests must be deterministic and free of
  wall-clock latency thresholds or `sleep`-based synchronization. Hardware benchmarks
  (`web/tools/bench.mjs`) run explicitly outside the hermetic gate.
- **Curation cadence**: audit and prune slow, flaky, or redundant tests whenever gate runtime
  reaches **80% of budget**, test count reaches **2x** the last curated baseline, or at least
  **biweekly**.

## Risk-Scaled Minimum Evidence

| Change class | Minimum evidence |
| --- | --- |
| Project-shape, `doctrine` skills, or OpenSpec | `scripts/check_project_shape.py`, `scripts/spec_trace_check.py --strict`, `openspec validate --all --strict`, `check_documentation_integrity`, and `shape-scan.sh` |
| Backend behavior (`src/main/`) | Focused `uv run pytest` plus `uv run ruff check` and `uv run ty check` |
| Static map & home products (`web/`, `src/main/home_products/`) | `npm --prefix web run gate`, `uv run pytest src/test/test_home_products.py src/test/test_map_assets.py`, `tools/check_compat.py`, and `uv run map-site-check` for site builds |
| Gate or landing tooling (`tools/`, `justfile`, `scripts/run_local_quality_gates.py`) | Full hermetic gate (`just gate` / `scripts/run_local_quality_gates.py --all`) plus gate contract unit tests |
| Official collectors or geodata ingestion | Rate-limit, bounded retry/cooldown, schema-drift, cache, and failure-diagnostic tests plus the source-safety impact note |
| Static export contract or publication store | `scripts/check_static_export_contract_governance.py`, `public-map-export`, and `public-map-verify --check contract --check parity` |
| Database schema or migration | Alembic upgrade/downgrade verification and PostgreSQL-backed integration tests |

Do not substitute a unit test for a required cross-boundary gate. Record any unrun check and
its blocker explicitly rather than downgrading the claim.
