# Agentic CI

## Purpose

Repository-wide hermetic gating, single-route landing, sound clone-local reuse, targeted edit-loop runners, local staging, semantic compatibility replay, offline reproducible packaging, and independent post-landing verification for parallel human and AI agent contributors. Every landed commit is judged offline from its own committed git objects so correctness rests on mechanical evidence rather than trust. This repository-wide contract supersedes the narrower v2-only `web/tools/{gate,land}.mjs` prototype tracked under `openspec/specs/agentic-landing/spec.md` (retained until owner-authorized retirement).

## Requirements

### Requirement: Hermetic committed-tree gate
The gate command (`tools/gate`) SHALL judge a target commit strictly from its committed git objects extracted directly from git trees and blobs (immune to `export-ignore` and checkout filters), offline inside a selective read-only sandbox without mounting `/home`, with a sanitized environment, an empty per-run home directory, pinned host tools declared in `tools/host-tools.json`, and lockfile-verified dependencies.

ID: REQ-agentic-ci-001
Source: about/craft-and-care/testing-and-verification.md #One Hermetic Gate and One Landing Route; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #13. Acceptance and review gate
Scope: v1-mandatory

#### Scenario: Dirty or untracked worktree is refused
- **WHEN** `tools/gate` is invoked in a repository with modified tracked files or untracked files, including when local git configuration hides untracked files
- **THEN** the gate refuses to run and exits with status 1 without modifying the worktree or index

#### Scenario: Tree containing a submodule is refused
- **WHEN** the target commit tree contains a gitlink submodule entry (mode `160000`)
- **THEN** the gate refuses the commit and exits with status 1

#### Scenario: Export-ignore attributes cannot omit committed files
- **WHEN** `.git/info/attributes` or `.gitattributes` marks a committed file with `export-ignore`
- **THEN** `tools/gate` still exports the exact committed blob into the isolated tree

#### Scenario: Missing or incompatible host prerequisite fails closed
- **WHEN** a required host binary declared in `tools/host-tools.json`, the offline sandbox, or a lockfile-verified dependency installation is missing or drifted
- **THEN** the gate exits with status 2, names the missing or drifted prerequisite, and performs no network download

#### Scenario: Committed tree runs isolated from ambient configuration and live worktrees
- **WHEN** `tools/gate` exports a clean commit and executes checks inside the offline sandbox
- **THEN** caller git overrides, `AGENTIC_CI_SANDBOX_ACTIVE=1`, `CDPATH`, `/home` dotfiles, sibling editable `.pth` links, and external network access cannot bypass isolation or alter the verdict

### Requirement: Anti-false-green suite integrity and summary cross-check
The gate SHALL reject hidden, skipped, focused, duplicated, retried, or unexecuted tests, reject unrecognized or disabled files in test directories, enforce finite non-raisable per-file hang timeouts, and cross-check every runner exit status against one strict completion summary.

ID: REQ-agentic-ci-002
Source: about/craft-and-care/testing-and-verification.md #Test-Suite Integrity; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #9. Change-safety matrix
Scope: v1-mandatory

#### Scenario: Skipped, focused, duplicated, or retried test fails the gate
- **WHEN** a gated test file contains skip, only, todo, xfail, flaky, retry, or aliased skip decorators, or defines duplicate test function names
- **THEN** the static hidden-test guard fails the gate and reports the offending file and line

#### Scenario: Unrecognized or disabled file in test directory fails the gate
- **WHEN** a gated test directory contains a renamed, disabled, symlink, or otherwise unrecognized file the runner will not execute
- **THEN** the gate fails and names the unrecognized entry

#### Scenario: Truncated, empty, or disagreeing summary fails the gate
- **WHEN** a test runner produces zero executed files, zero test cases in a file, an unexecuted journey module, a missing or duplicate summary line, or a summary disagreeing with its exit status
- **THEN** the gate rejects the run and exits with status 1

#### Scenario: Per-file hang timeout must be finite and cannot exceed default
- **WHEN** a caller supplies NaN, infinite, non-positive, or above-default timeout limits (`> 150` seconds or scale `> 1.0`)
- **THEN** the gate refuses the invocation with status 1
- **AND** lowering the per-file timeout is permitted and terminates a hanging test with failure

### Requirement: Three-layer clone-local reuse with soundness guarantees
The gate SHALL maintain three clone-local reuse layers under `<git-common-dir>/agentic-ci-cache/` (`gate-pass`, `dep-cache`, and `test-reuse`) without reading caller environment overrides, using non-blocking dependency locks, curated host-tool paths, neutral read-only sandbox mounts, physical per-unit input isolation, sticky failure markers, `FLAKY` detection, and `--no-reuse` cold audit.

ID: REQ-agentic-ci-003
Source: about/craft-and-care/testing-and-verification.md #Test-Suite Integrity; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #9. Change-safety matrix
Scope: v1-mandatory

#### Scenario: Identical tree reuses gate-pass until inputs, tools, or unit failures change
- **WHEN** a committed tree passes the gate and is gated again with unchanged host tools, runtime binaries, and flags
- **THEN** Layer 1 `gate-pass` returns a passing verdict only if none of its referenced unit keys has a sticky `.fail` marker
- **AND** changing the tree, host-tool manifest, runtime binary digest, or recording a unit failure invalidates Layer 1 reuse

#### Scenario: Narrowed test fails immediately on undeclared file or module read
- **WHEN** a test unit declares narrowed inputs via `# test-reuse: inputs` and attempts to read an undeclared file or import an undeclared package from a live worktree
- **THEN** physical mount isolation and sanitized `.venv` cause the read or import to fail immediately

#### Scenario: Sticky failure triggers FLAKY and invalidates tree pass
- **WHEN** a test key records a `.fail` marker and later passes under identical keyed inputs, including during `--no-reuse` cold audit
- **THEN** the gate reports `FLAKY`, exits with status 1, and deletes any Layer 1 `gate-pass` marker for that tree

#### Scenario: Host prerequisite failure is never recorded as sticky test failure
- **WHEN** a run fails with exit status 2 due to a missing host tool or drifted offline dependency cache
- **THEN** no sticky `.fail` marker is written
- **AND** a subsequent run after host repair passes without being flagged as `FLAKY`

#### Scenario: Dependency cache serves allowlisted packages inside bwrap and self-heals corruption
- **WHEN** Layer 2 `dep-cache` hits on a subsequent run, encounters a busy non-blocking lock, or detects corrupt entry metadata
- **THEN** hits mount allowlisted third-party packages at a neutral read-only path inside the sandbox without exposing the cache store, lock contention falls back immediately, and corruption self-heals after releasing the shared lock

### Requirement: Single-route landing with governance trailers and serialization
The landing command (`tools/land`) SHALL be the sole development route to the landing branch, enforcing pre-flight hygiene, governance trailers, clone-local non-inheritable OS file locking, private-ref integration with squash, committed-object full-scope gate verification, fast-forward push with bounded retries, and safe post-push branch updates.

ID: REQ-agentic-ci-004
Source: about/craft-and-care/testing-and-verification.md #One Hermetic Gate and One Landing Route; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #13. Acceptance and review gate
Scope: v1-mandatory

#### Scenario: Pre-flight hygiene and governance trailers are enforced
- **WHEN** `tools/land` runs on the landing branch, on detached `HEAD`, with uncommitted or untracked files, with missing or malformed `Review:` trailers, with `Review: none` on high-risk tooling/runtime paths or deleted/moved/renamed test files, with new `REQ-` IDs lacking `Scope-Review:`, or with removed `REQ-` IDs lacking complete `Removes-Requirements:`
- **THEN** `tools/land` refuses before modifying the remote or local branch and exits with status 1

#### Scenario: Concurrent landings serialize on a non-inheritable clone lock
- **WHEN** two worktrees of the same clone invoke `tools/land` concurrently
- **THEN** the second landing waits on the `<git-common-dir>` `O_CLOEXEC` OS `flock`, reports lock wait time separately from gate time, and child subprocesses never inherit the lock file descriptor

#### Scenario: Multi-commit branch integrates and squashes cleanly without touching FETCH_HEAD
- **WHEN** a multi-commit feature branch lands onto the remote landing branch
- **THEN** `tools/land` fetches into a private ref without overwriting `FETCH_HEAD`, rebases and squashes into one commit preserving tip metadata, folded multi-line trailers, and an `Earlier commits:` summary, and leaves the caller branch untouched on conflict

#### Scenario: Gate is extracted from candidate git objects and verified against full-scope pass marker
- **WHEN** `tools/land` gates the squashed candidate commit
- **THEN** it extracts `tools/` directly from that commit's git objects, requires `tools/host-tools.json`, and requires exit status 0, a matching strict `GATE_SUMMARY: status=PASS` line, and a matching full-scope (`scope=all`) Layer 1 `gate-pass` marker for the candidate tree and digest

#### Scenario: Push retry and post-push branch safety hold under concurrent moves or checkout switches
- **WHEN** the fast-forward push is rejected because the remote landing branch advanced during the gate, or when the worktree switches branches or gains commits during landing
- **THEN** `tools/land` re-integrates and re-gates up to 5 attempts (failing immediately if remote did not move)
- **AND** it never runs `git reset --hard` against a switched checkout or dirty worktree, printing an exact `git rebase --onto` command if the landed branch gained commits meanwhile

### Requirement: Independent post-landing cold watcher
The watcher command (`tools/watch-main`) SHALL serialize per clone, inspect the remote landing branch from an independent unshared clone using branch-scoped private ancestry refs, execute the head commit's own gate cold with `--no-reuse --no-dep-cache`, support an optional regression issue hook, and distinguish clean passes, repository regressions, and host prerequisite failures by exit status.

ID: REQ-agentic-ci-005
Source: about/craft-and-care/testing-and-verification.md #One Hermetic Gate and One Landing Route; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #13. Acceptance and review gate
Scope: v1-mandatory

#### Scenario: Clean cold verification advances branch-scoped private last-seen ref
- **WHEN** a new fast-forward commit on the watched remote branch passes its own cold gate
- **THEN** `tools/watch-main` records an immutable pass log and structured JSON report, advances its branch-scoped private `last-seen` ref, and exits with status 0

#### Scenario: Repository regression or force-push writes immutable evidence
- **WHEN** the cold gate fails with status 1 or the remote head does not descend from the branch-scoped private `last-seen` or `observed` ref
- **THEN** `tools/watch-main` writes an immutable per-run log and structured JSON regression report, runs `--issue-cmd` if configured, and exits with status 1 without advancing `last-seen`

#### Scenario: Host prerequisite or local log I/O failure leaves head pending without false regression
- **WHEN** remote resolution/fetching fails, writing logs fails with `OSError`, or the cold gate exits with status 2
- **THEN** `tools/watch-main` exits with status 2, emits no regression failure report, and leaves `last-seen` unchanged for retry after repair

### Requirement: Phased parallel execution and offline structural guards
The gate SHALL execute build/lint checks, offline structural guards (module dependency direction including relative imports, documentation integrity with zero legacy debt, requirement traceability, workflow adapter validation, project shape, and size budgets), and test suites in phases under bounded CPU budgets, emitting an advisory warning at 80% of the wall-clock budget without failing the verdict.

ID: REQ-agentic-ci-006
Source: about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #2. Current and target dependency arrows; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #9. Change-safety matrix
Scope: v1-mandatory

#### Scenario: Forbidden module dependency direction including relative imports fails Phase 2
- **WHEN** `web/src/core/` imports React, MapLibre, `ui/`, or `map/`, or `src/main/home_products/` imports SQLAlchemy, FastAPI, `main.db`, or `main.webservice`, or `src/main/public_export/` imports `main.webservice.routes` (directly or via relative import)
- **THEN** the offline module dependency guard fails the gate and names the offending file and resolved import

#### Scenario: Broken documentation structure fails Phase 2
- **WHEN** a guarded Markdown document under `about/` (excluding `about/archive/`), `docs/CI_QUALITY_GATES.md`, or `web/README.md` lacks an opening H1 title, leaves a code fence unclosed, or contains a broken relative link or local heading anchor
- **THEN** the documentation integrity guard fails the gate and reports the file and violation

#### Scenario: Advisory wall-clock warning never fails a passing gate
- **WHEN** a full cold gate passes while exceeding 80% of the configured advisory wall-clock budget
- **THEN** the gate emits an advisory curation warning and still exits with status 0 and `GATE_SUMMARY: status=PASS`

### Requirement: Fast targeted and graph-affected test execution
The edit-loop test runners (`tools/test` and `tools/test-affected`) SHALL run filtered tests in seconds with strict completion verification and select affected test targets from a mechanical Python AST and TypeScript import graph since a base ref, falling back to the full suite on root configuration, lockfile, tooling, or shared-fixture changes without hand-written file maps.

ID: REQ-agentic-ci-007
Source: about/craft-and-care/testing-and-verification.md #Test-Suite Integrity; about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #9. Change-safety matrix
Scope: v1-mandatory

#### Scenario: Filter matching zero tests fails visibly
- **WHEN** `tools/test <filter>` matches zero test files or executes zero test cases
- **THEN** the runner fails with status 1 instead of reporting a vacuous pass

#### Scenario: Mechanical import graph selects affected tests and falls back on root config changes
- **WHEN** `tools/test-affected` inspects a change to a library module vs a change to root configuration, lockfiles, `tools/`, or shared fixtures
- **THEN** module changes select only transitively importing tests, whereas root config or lockfile changes fall back to the full test suite

### Requirement: Deterministic local staging and semantic compatibility baselines
The repository SHALL provide a one-file deterministic synthetic staging runner (`staging/smoke.scenario.json` and `tools/stage`) and immutable semantic compatibility baselines (`compatibility/v2.0.0/` and `tools/check_compat.py`), both replayed automatically inside `tools/gate` whenever present.

ID: REQ-agentic-ci-008
Source: about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #10. Behavior-preserving migration slices; about/craft-and-care/testing-and-verification.md #One Hermetic Gate and One Landing Route
Scope: v1-mandatory

#### Scenario: Gate replays committed staging and compatibility fixtures
- **WHEN** `staging/smoke.scenario.json` and `compatibility/v2.0.0/` are present in the committed tree
- **THEN** `tools/gate` replays both checks offline on an ephemeral loopback port and fails if either drifts or fails

#### Scenario: Historical compatibility baseline is never mutated and rejects tampering or breaking changes
- **WHEN** `tools/check_compat.py` replays committed `compatibility/v2.0.0/` baselines against current `src/main/home_products` schemas and calculation rules
- **THEN** verification reads the committed fixtures read-only and rejects hash tampering or semantic schema/calculation regressions

### Requirement: Offline reproducible packaging and independent verification
The packaging tooling (`tools/package` and `tools/verify-release`) SHALL build release deliverables exclusively from committed `HEAD` offline against locked dependencies with zero leaked host paths, write a `release.json` SHA-256 receipt atomically last, and verify outputs with an independent non-executing inspector.

ID: REQ-agentic-ci-009
Source: about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md #13. Acceptance and review gate; about/craft-and-care/testing-and-verification.md #One Hermetic Gate and One Landing Route
Scope: v1-mandatory

#### Scenario: Dirty worktree is refused by packaging
- **WHEN** `tools/package` is invoked on a dirty or untracked worktree
- **THEN** packaging refuses with status 1 and writes no `release.json` receipt or partial output directory

#### Scenario: Independent verifier catches missing, stray, tampered, or host-path-leaking deliverables
- **WHEN** any packaged artifact digest differs from `release.json`, a stray untracked file exists, or a host workspace path leaks into release metadata or bundles
- **THEN** `tools/verify-release` exits with status 1 without executing packaged code

## Source References

- `about/craft-and-care/testing-and-verification.md`
- `about/legends-and-lore/rfcs/0005-modular-boundaries-and-change-safety.md`
