# Agentic CI and Local Quality Gates

`Tzeusy/sg-property-map` (Property Agent) uses a local-first agentic CI posture: one hermetic local gate (`tools/gate` / `just gate`) is the merge authority, one landing command (`tools/land` / `just land`) is the sole development route to `main`, and an independent cold watcher (`tools/watch-main`) verifies landed commits from an unshared clone. Executable requirements live in [agentic-ci/spec.md](../openspec/specs/agentic-ci/spec.md).

## Production-Sensitivity Verdict and Trust Boundary

- **Production-sensitivity verdict:** `main` is **not production-sensitive**. Landing commits to `main` deploys nothing and mutates no public endpoint or production database. Public site publication to the `gh-pages` branch of `Tzeusy/sg-property-map` is a separate explicit operator workflow (`scripts/refresh_and_publish.sh`) with its own `map-site-check` verification. Direct landing therefore targets `main` via `tools/land`.
- **Tamper-resistance limit:** Local landing defends against accidental regressions, stale rebases, hidden skips, and unkeyed state, not deliberate host tampering. Until server-side enforcement exists, `tools/watch-main` provides the independent cold second look from an unshared clone with zero shared caches.
- **Supplemental full-stack local gate:** `scripts/run_local_quality_gates.py` remains the supplemental **authoritative** exact-head JSON report runner for PostgreSQL-backed backend integration tests, static-export contract/parity verification, supply-chain audit checks, and `web/` checks whenever changes cross database or dependency boundaries.
- **GitHub Actions role:** [ci.yml](../.github/workflows/ci.yml) is a **manual** (`workflow_dispatch`), self-hosted, **advisory** mirror only. Its absence, queue, billing, or status is never a merge blocker.

## Phase 1 Audit Summary

| Audit area | Finding |
| --- | --- |
| **Stack** | [Observed] Python 3.12 (`uv`, `ruff`, `ty`, `pytest`), TypeScript + React 19 + Vite + MapLibre GL under `web/` (`npm`, `eslint`, `vitest`, Playwright), PostgreSQL/PostGIS (`docker/postgres/Dockerfile`) for offline analytical storage, and `just` at repo root ([justfile](../justfile)). |
| **OS and Linux primitives** | [Observed] Linux x86_64 host with `O_CLOEXEC` non-inheritable `fcntl.flock`, `bwrap` (`bubblewrap`) selective read-only OS/toolchain bind mounts (never mounting `/home`), `--tmpfs /dev/shm`, `--tmpfs /tmp`, `--tmpfs /run`, `--remount-ro /`, and `--unshare-net`. |
| **Offline capability** | [Observed] Locked Python verification runs offline via `uv sync --frozen --check --offline --no-install-project --inexact`; `web/node_modules/.package-lock.json` integrity verifies offline against `web/package-lock.json`; Playwright Chromium lives in a host cache mounted read-only at a neutral sandbox path; host binaries are pinned in [host-tools.json](../tools/host-tools.json). |
| **Determinism seams** | [Observed] Direct git tree/blob extraction (`git ls-tree` + `git cat-file --batch`, immune to `export-ignore`), sanitized `.venv-ro` excluding editable `.pth` pointers, synthetic city fixtures (`web/fixtures/city`), ephemeral `port=0` servers, empty per-run `HOME`, and zero wall-clock assertions. |
| **Git and hosting** | [Observed] Linked git worktrees share `<git-common-dir>`, zero git submodules exist, and `main` is unprotected for local fast-forward landing; GitHub Actions is manual-only. |
| **Specs and doctrine** | [Observed] Five-pillar `about/` and OpenSpec (`openspec/`) govern the repository; verification standards live in [testing-and-verification.md](../about/craft-and-care/testing-and-verification.md) and [RFC 0005](../about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md). |

## Phase 2 Component Mapping

| Agentic CI component | Repository mechanism | `just` recipe | Notes and constraints |
| --- | --- | --- | --- |
| **Hermetic gate** | `tools/gate` + `tools/ci_lib.py` | `just gate`, `just gate-cold` | Direct git object extraction, refuses dirty/untracked/submodules, selective zero-`/home` `bwrap --unshare-net --remount-ro /` sandbox, sanitized `.venv-ro`. |
| **Single-route landing** | `tools/land` | `just land` | `O_CLOEXEC` `flock` in `<git-common-dir>`, private fetch ref, squash preserving tip and folded trailers, committed-object full-scope gate + pass-marker verification, fast-forward push (max 5 retries). |
| **Post-landing cold watcher** | `tools/watch-main` | `just watch-main` | Clone-locked unshared clone, branch-scoped private refs, force-push detection, cold `--no-reuse --no-dep-cache` gate, optional `--issue-cmd` hook. |
| **Host-tool manifest** | [host-tools.json](../tools/host-tools.json) | *(enforced by gate)* | Curated symlink `PATH`; hashes canonical binaries, version probes, Python runtime, `ty`, and Playwright Chromium. |
| **Three-layer reuse** | `<git-common-dir>/agentic-ci-cache/` | *(managed by gate)* | `gate-pass` (cross-checked against unit `.fail` markers), `dep-cache` (allowlisted third-party only, neutral `.dep-ro/node_modules` mount, non-blocking `flock`, LRU, self-heal), `test-reuse` (per-unit isolated mounts, sticky `.fail`, `FLAKY` detection). |
| **Structural guards** | Phase 2 inside `tools/gate` | `just gate`, `just shape-scan` | Hidden/aliased/duplicate test + unrecognized-file scan, offline Python AST (with relative imports) & TS dependency direction, docs H1/fence/link/anchor integrity, budgets, OpenSpec & workflow-adapter validation, project shape. |
| **Targeted & affected tests** | `tools/test`, `tools/test-affected` | `just test`, `just test-affected` | Fast edit-loop filter with strict summary cross-check and mechanical Python AST / TS import-graph selector with root-config/lockfile full fallback. |
| **Staging & compatibility** | `staging/smoke.scenario.json`, `tools/stage`, `compatibility/v2.0.0/`, `tools/check_compat.py` | `just stage` | Ephemeral loopback local staging replay and immutable v2.0.0 home-products semantic compatibility verification replayed inside `tools/gate`. |
| **Offline packaging & verifier** | `tools/package`, `tools/verify-release` | `just package`, `just verify-release` | Builds reproducible offline bundle from committed `HEAD`, writes `evidence.json` and atomic-last `release.json` SHA-256 receipt; non-executing verifier checks digests and zero host-path leaks. |

## Usage

```bash
# Hermetic committed-tree gate (warm clone-local reuse or cold audit)
just gate
just gate-cold

# Single-route landing onto origin/main
just land

# Fast targeted and mechanically selected affected edit-loop tests
just test test_agentic_ci_gate
just test-affected

# One-file deterministic local staging replay
just stage

# Offline reproducible release packaging and non-executing verification
just package --out build/release
just verify-release build/release

# Independent cold watcher against an explicit remote URL/path in an unshared clone
just watch-main \
  --remote /path/to/repo.git \
  --branch main \
  --clone-dir /var/tmp/pa-watch-clone \
  --log-dir /var/tmp/pa-watch-logs \
  --venv /path/to/.venv \
  --web-node-modules /path/to/web/node_modules

# Supplemental full-stack PostgreSQL / supply-chain local gate report
uv run python scripts/run_local_quality_gates.py \
  --base-ref origin/main \
  --expect-head "$(git rev-parse HEAD)" \
  --report-json build/local-quality-gates/report.json
```

## Governance Trailers and Exit Codes

Every branch landed through `tools/land` carries required trailers on its tip commit:

- `Review: none — <reason>` for routine changes, or `Review: <N> round(s) — <summary>` (`N >= 1`). `Review: none` is refused whenever the diff touches high-risk paths (`tools/`, `web/tools/`, `.github/workflows/`, `scripts/`, `openspec/`, `about/heart-and-soul/`, `src/main/` outside `src/main/home_products/`, `justfile`, `docker/postgres/Dockerfile`, `config/dependency_policy.json`, `web/{landing,budgets,requirements,package,package-lock,tsconfig}.json`, `web/{vitest.config,vite.config}.ts`, `web/eslint.config.js`, `pyproject.toml`, `uv.lock`) or deletes, moves, or renames any test file.
- `Scope-Review: <summary>` whenever new `REQ-*` IDs appear under `openspec/`.
- `Removes-Requirements: <REQ-...>` naming every removed `REQ-*` ID whenever requirement IDs are deleted from `openspec/` (folded multi-line values supported).

| Exit code | Meaning | Side effects |
| --- | --- | --- |
| `0` | Passed (`GATE_SUMMARY: status=PASS`) | Records `gate-pass` / `.pass` evidence; `watch-main` advances branch-scoped `last-seen`. |
| `1` | Repository failure, `FLAKY` test, or history rewrite (`status=FAIL`) | Invalidates `gate-pass`; records sticky `.fail`; `watch-main` writes immutable log + JSON report and invokes `--issue-cmd` if configured. |
| `2` | Host, log-I/O, or prerequisite failure (`status=PREREQ`) | Writes no sticky `.fail` and no regression report; `watch-main` leaves head pending for retry after repair. |
