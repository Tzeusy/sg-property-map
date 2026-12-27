#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Run the repository's authoritative local exact-head quality gates."""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_SCHEMA_VERSION = 1

CONDITIONAL_SELECTIONS = ("specs", "shape", "static_public", "browser")

GATE_POLICY_PATHS = (
    ".github/workflows/ci.yml",
    ".github/dependabot.yml",
    "config/dependency_policy.json",
    "scripts/run_local_quality_gates.py",
    "scripts/prepare_local_test_database.py",
    "scripts/check_ci_quality_gates.py",
    "scripts/check_supply_chain_policy.py",
    "src/test/test_ci_quality_gates.py",
    "src/test/test_supply_chain_policy.py",
    "docs/CI_QUALITY_GATES.md",
    "about/archive/decisions/2026-07-19-local-first-quality-gates.md",
    "about/craft-and-care/testing-and-verification.md",
    "about/craft-and-care/review-and-documentation.md",
    "AGENTS.md",
)
SPEC_PATHS = (
    "openspec/**",
    "docs/openspec/**",
    "scripts/spec_trace_check.py",
)
SHAPE_PATHS = (
    ".github/workflows/ci.yml",
    ".claude/skills/**",
    ".codex/skills/**",
    ".gemini/skills/**",
    ".opencode/skills/**",
    "about/**",
    "openspec/**",
    "scripts/check_project_shape.py",
)
WEB_SHARED_HOTSPOTS = (
    "web/src/**",
    "web/vite.config.ts",
)
STATIC_PUBLIC_PATHS = (
    ".github/workflows/ci.yml",
    "scripts/build_map_site.sh",
    "scripts/check_static_export_contract_governance.py",
    "scripts/publish_static_public_to_repo.sh",
    "src/main/home_products/**",
    "src/main/public_export/**",
    "src/test/test_home_products.py",
    "src/test/test_static_export_contract_governance.py",
    "src/test/test_static_public_export.py",
    "src/test/test_static_public_parity_gates.py",
    *WEB_SHARED_HOTSPOTS,
)
BROWSER_PATHS = (
    ".github/workflows/ci.yml",
    "web/budgets.json",
    "web/journeys/**",
    "web/package.json",
    "web/package-lock.json",
    "web/requirements.json",
    "web/tools/**",
    *WEB_SHARED_HOTSPOTS,
)
SELECTION_PATTERNS: Mapping[str, tuple[str, ...]] = {
    "specs": (*SPEC_PATHS, *GATE_POLICY_PATHS),
    "shape": (*SHAPE_PATHS, *GATE_POLICY_PATHS),
    "static_public": (*STATIC_PUBLIC_PATHS, *GATE_POLICY_PATHS),
    "browser": (*BROWSER_PATHS, *GATE_POLICY_PATHS),
}


@dataclass(frozen=True)
class Gate:
    id: str
    name: str
    argv: tuple[str, ...]
    selection: str
    cwd: str = "."
    env: tuple[tuple[str, str], ...] = ()
    blocking: bool = True


@dataclass(frozen=True)
class GateResult:
    id: str
    name: str
    argv: tuple[str, ...]
    cwd: str
    status: str
    returncode: int | None
    duration_seconds: float
    log_path: str
    blocking: bool = True


@dataclass(frozen=True)
class ChangeSelection:
    matches: Mapping[str, tuple[str, ...]]

    def rationale(self, name: str) -> str:
        paths = self.matches[name]
        if paths:
            return f"selected by changed path(s): {', '.join(paths)}"
        return "not selected: no matching changed path"


@dataclass(frozen=True)
class GitIdentity:
    base_ref: str
    base_sha: str
    merge_base_sha: str
    head_sha: str


@dataclass(frozen=True)
class GitContext:
    identity: GitIdentity
    changed_paths: tuple[str, ...]


LOCAL_TEST_DATABASE_URL = (
    "postgresql+asyncpg://property_agent:property_agent@localhost:54321/"
    "test_property_agent_{head_short}_{run_id}"
)

GATES = (
    Gate("python-dependencies", "Python dependency sync", ("uv", "sync", "--frozen"), "mandatory"),
    Gate(
        "web-dependencies",
        "Web dependency sync",
        ("npm", "--prefix", "web", "ci"),
        "mandatory",
    ),
    Gate(
        "supply-chain-policy",
        "Dependency vulnerability and license policy",
        (
            "uv",
            "run",
            "python",
            "scripts/check_supply_chain_policy.py",
            "--generate-reports",
            "--reports-dir",
            "build/supply-chain",
        ),
        "mandatory",
    ),
    Gate(
        "supply-chain-removal-tests",
        "Dependency override and compatibility removal tests",
        (
            "uv",
            "run",
            "python",
            "scripts/check_supply_chain_policy.py",
            "--test-override-removal",
        ),
        "mandatory",
    ),
    Gate(
        "supply-chain-tests",
        "Supply-chain policy tests",
        ("uv", "run", "pytest", "-q", "src/test/test_supply_chain_policy.py"),
        "mandatory",
    ),
    Gate(
        "postgres-ready",
        "Local PostgreSQL readiness",
        ("pg_isready", "-h", "localhost", "-p", "54321", "-U", "property_agent", "-d", "postgres"),
        "mandatory",
    ),
    Gate(
        "postgres-test-database",
        "Exact-head test database reset",
        (
            "uv",
            "run",
            "python",
            "scripts/prepare_local_test_database.py",
            "--database-name",
            "test_property_agent_{head_short}_{run_id}",
        ),
        "mandatory",
    ),
    Gate(
        "diff-sanity",
        "Diff sanity",
        ("git", "diff", "--check", "{merge_base}..{head}"),
        "mandatory",
    ),
    Gate(
        "local-gate-contract",
        "Local gate contract",
        ("uv", "run", "python", "scripts/check_ci_quality_gates.py"),
        "mandatory",
    ),
    Gate(
        "local-gate-tests",
        "Local gate contract tests",
        ("uv", "run", "pytest", "-q", "src/test/test_ci_quality_gates.py"),
        "mandatory",
    ),
    Gate("python-lint", "Python lint", ("uv", "run", "ruff", "check", "."), "mandatory"),
    Gate("python-typecheck", "Python typecheck", ("uv", "run", "ty", "check"), "mandatory"),
    Gate(
        "static-export-contracts",
        "Static export contracts",
        ("uv", "run", "python", "scripts/check_static_export_contract_governance.py"),
        "mandatory",
    ),
    Gate(
        "backend-tests",
        "Backend tests",
        (
            "uv",
            "run",
            "pytest",
            "--tb=short",
            "-q",
            "--junitxml=build/test-results/backend.xml",
        ),
        "mandatory",
    ),
    Gate(
        "web-lint",
        "Web lint",
        ("npm", "--prefix", "web", "run", "lint"),
        "mandatory",
    ),
    Gate(
        "web-typecheck",
        "Web typecheck",
        ("npm", "--prefix", "web", "run", "typecheck"),
        "mandatory",
    ),
    Gate(
        "web-build",
        "Web build",
        ("npm", "--prefix", "web", "run", "build"),
        "mandatory",
    ),
    Gate(
        "web-city",
        "Web synthetic city",
        ("npm", "--prefix", "web", "run", "city"),
        "mandatory",
    ),
    Gate(
        "web-unit-tests",
        "Web unit tests",
        ("npm", "--prefix", "web", "run", "test"),
        "mandatory",
    ),
    Gate(
        "openspec-strict",
        "OpenSpec strict validation",
        ("npx", "--yes", "@fission-ai/openspec@1.3.1", "validate", "--all", "--strict"),
        "mandatory",
    ),
    Gate(
        "changed-spec-trace",
        "Changed spec trace validation",
        ("python3", "scripts/spec_trace_check.py", ".", "--strict"),
        "specs",
    ),
    Gate(
        "project-shape",
        "Project shape and links",
        ("python3", "scripts/check_project_shape.py", "."),
        "shape",
    ),
    Gate(
        "static-public-export",
        "Static public export",
        ("uv", "run", "public-map-export", "--output-dir", "build/static-public-parity/public-map"),
        "static_public",
        env=(("DATABASE_URL", LOCAL_TEST_DATABASE_URL),),
    ),
    Gate(
        "static-public-verify",
        "Static public contract and parity",
        (
            "uv",
            "run",
            "public-map-verify",
            "--output-dir",
            "build/static-public-parity/public-map",
            "--check",
            "contract",
            "--check",
            "parity",
            "--report-json",
            "build/static-public-parity/parity-report.json",
        ),
        "static_public",
        env=(("DATABASE_URL", LOCAL_TEST_DATABASE_URL),),
    ),
    Gate(
        "static-parity-fixtures",
        "Static parity fixtures",
        ("uv", "run", "pytest", "-q", "src/test/test_static_public_parity_gates.py"),
        "static_public",
        env=(("DATABASE_URL", LOCAL_TEST_DATABASE_URL),),
    ),
    Gate(
        "web-gate",
        "Web map gate (probe, journeys, budgets)",
        ("npm", "--prefix", "web", "run", "gate"),
        "browser",
    ),
    Gate(
        "postgres-test-database-cleanup",
        "Run-scoped test database cleanup",
        (
            "uv",
            "run",
            "python",
            "scripts/prepare_local_test_database.py",
            "--drop",
            "--database-name",
            "test_property_agent_{head_short}_{run_id}",
        ),
        "mandatory",
        blocking=False,
    ),
)


def _path_matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/**"):
        return path == pattern[:-3] or path.startswith(pattern[:-2])
    return fnmatch.fnmatchcase(path, pattern)


def classify_changed_paths(paths: Iterable[str]) -> ChangeSelection:
    """Return matched paths for every conservative risk selection."""

    normalized = tuple(sorted({path.strip("/") for path in paths if path.strip("/")}))
    matches = {
        name: tuple(
            path for path in normalized if any(_path_matches(path, pattern) for pattern in patterns)
        )
        for name, patterns in SELECTION_PATTERNS.items()
    }
    return ChangeSelection(matches=matches)


def select_gates(
    selection: ChangeSelection,
    *,
    required_gate_ids: set[str] | frozenset[str] = frozenset(),
    all_conditionals: bool = False,
) -> tuple[Gate, ...]:
    """Select mandatory gates plus path-selected or explicitly required gates."""

    known_ids = {gate.id for gate in GATES}
    unknown = sorted(required_gate_ids - known_ids)
    if unknown:
        raise ValueError(f"unknown required gate(s): {', '.join(unknown)}")
    return tuple(
        gate
        for gate in GATES
        if gate.selection == "mandatory"
        or all_conditionals
        or bool(selection.matches[gate.selection])
        or gate.id in required_gate_ids
    )


def _git(repo_root: Path, *args: str) -> str:
    return subprocess.check_output(
        ("git", *args), cwd=repo_root, text=True, stderr=subprocess.STDOUT
    ).strip()


def resolve_git_context(repo_root: Path, base_ref: str) -> GitContext:
    """Resolve the exact checked-out head and its diff from the merge base."""

    base_sha = _git(repo_root, "rev-parse", base_ref)
    head_sha = _git(repo_root, "rev-parse", "HEAD")
    merge_base_sha = _git(repo_root, "merge-base", base_sha, head_sha)
    changed = _git(
        repo_root,
        "diff",
        "--name-only",
        "--no-renames",
        f"{merge_base_sha}..{head_sha}",
    )
    return GitContext(
        identity=GitIdentity(base_ref, base_sha, merge_base_sha, head_sha),
        changed_paths=tuple(path for path in changed.splitlines() if path),
    )


def repository_state_errors(*, expected_head: str, actual_head: str, porcelain: str) -> list[str]:
    errors: list[str] = []
    if actual_head != expected_head:
        errors.append(
            f"HEAD moved during local quality gates: expected {expected_head}, found {actual_head}"
        )
    if porcelain.strip():
        errors.append("worktree is dirty; exact-head evidence requires committed files")
    return errors


def _safe_environment(extra: Sequence[tuple[str, str]]) -> dict[str, str]:
    blocked_fragments = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
    blocked_names = {"ONEMAP_EMAIL", "DATABASE_URL"}
    env = {
        name: value
        for name, value in os.environ.items()
        if name not in blocked_names
        and not any(fragment in name.upper() for fragment in blocked_fragments)
    }
    env.update(
        {
            "ENABLE_TELEMETRY": "false",
        }
    )
    env.update(dict(extra))
    return env


def _default_executor(repo_root: Path) -> Callable[[Gate, Path], int]:
    def execute(gate: Gate, log_path: Path) -> int:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                gate.argv,
                cwd=repo_root / gate.cwd,
                env=_safe_environment(gate.env),
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            )
        return completed.returncode

    return execute


def execute_gate_plan(
    gates: Sequence[Gate],
    *,
    repo_root: Path,
    log_dir: Path,
    executor: Callable[[Gate, Path], int] | None = None,
    on_result: Callable[[tuple[GateResult, ...]], None] | None = None,
) -> tuple[GateResult, ...]:
    """Run every selected gate and retain later evidence after ordinary failures."""

    run = executor or _default_executor(repo_root)
    if not log_dir.is_absolute():
        log_dir = repo_root / log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    results: list[GateResult] = []
    for gate in gates:
        log_path = log_dir / f"{gate.id}.log"
        started = time.monotonic()
        try:
            returncode = run(gate, log_path)
            status = "passed" if returncode == 0 else "failed"
        except KeyboardInterrupt:
            returncode = None
            status = "interrupted"
        except OSError as exc:
            log_path.write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
            returncode = None
            status = "error"
        result = GateResult(
            id=gate.id,
            name=gate.name,
            argv=gate.argv,
            cwd=gate.cwd,
            status=status,
            returncode=returncode,
            duration_seconds=round(time.monotonic() - started, 3),
            log_path=str(log_path.relative_to(repo_root)),
            blocking=gate.blocking,
        )
        results.append(result)
        if on_result is not None:
            on_result(tuple(results))
        if status == "interrupted":
            raise KeyboardInterrupt
    return tuple(results)


def build_report(
    *,
    identity: GitIdentity,
    changed_paths: Sequence[str],
    selection: ChangeSelection,
    results: Sequence[GateResult],
    final_head: str,
    final_porcelain: str,
    complete: bool = True,
) -> dict[str, Any]:
    """Build the versioned report without environment values or embedded logs."""

    failures = [
        f"{result.id} {result.status} with exit code {result.returncode}"
        for result in results
        if result.status != "passed" and result.blocking
    ]
    warnings = [
        f"{result.id} {result.status} with exit code {result.returncode}"
        for result in results
        if result.status != "passed" and not result.blocking
    ]
    failures.extend(
        repository_state_errors(
            expected_head=identity.head_sha,
            actual_head=final_head,
            porcelain=final_porcelain,
        )
    )
    if not complete:
        failures.append("gate execution incomplete")
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "identity": {
            "base_ref": identity.base_ref,
            "base_sha": identity.base_sha,
            "merge_base_sha": identity.merge_base_sha,
            "head_sha": identity.head_sha,
            "final_head_sha": final_head,
        },
        "changed_paths": list(changed_paths),
        "selection": {
            name: {
                "matched_paths": list(selection.matches[name]),
                "rationale": selection.rationale(name),
            }
            for name in CONDITIONAL_SELECTIONS
        },
        "results": [asdict(result) for result in results],
        "failures": failures,
        "warnings": warnings,
        "conclusion": "success" if not failures else "failure",
        "authoritative": not failures,
    }


def write_report(path: Path, report: Mapping[str, Any]) -> None:
    """Atomically persist a report so interruption never leaves partial JSON."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def _materialize_gates(
    gates: Sequence[Gate], identity: GitIdentity, *, run_id: str
) -> tuple[Gate, ...]:
    format_values = {
        "base": identity.base_sha,
        "merge_base": identity.merge_base_sha,
        "head": identity.head_sha,
        "head_short": identity.head_sha[:12],
        "run_id": run_id,
    }
    return tuple(
        replace(
            gate,
            argv=tuple(value.format(**format_values) for value in gate.argv),
            env=tuple((name, value.format(**format_values)) for name, value in gate.env),
        )
        for gate in gates
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-ref", default="origin/main")
    parser.add_argument("--expect-head")
    parser.add_argument("--report-json", type=Path)
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--all", dest="all_conditionals", action="store_true")
    parser.add_argument(
        "--require-gate",
        action="append",
        default=[],
        help="Add a conditional gate by ID; mandatory gates cannot be skipped",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    context = resolve_git_context(REPO_ROOT, args.base_ref)
    if args.expect_head and context.identity.head_sha != args.expect_head:
        print(
            f"Expected HEAD {args.expect_head}, found {context.identity.head_sha}",
            flush=True,
        )
        return 2
    selection = classify_changed_paths(context.changed_paths)
    run_id = uuid4().hex[:12]
    gates = _materialize_gates(
        select_gates(
            selection,
            required_gate_ids=set(args.require_gate),
            all_conditionals=args.all_conditionals,
        ),
        context.identity,
        run_id=run_id,
    )
    if args.plan:
        for gate in gates:
            print(f"{gate.id}\t{gate.selection}\t{' '.join(gate.argv)}")
        return 0

    report_path = args.report_json or (
        REPO_ROOT / "build" / "local-quality-gates" / f"{context.identity.head_sha}.json"
    )
    if not report_path.is_absolute():
        report_path = REPO_ROOT / report_path
    log_dir = report_path.parent / f"{report_path.stem}.logs"

    initial_head = _git(REPO_ROOT, "rev-parse", "HEAD")
    initial_porcelain = _git(REPO_ROOT, "status", "--porcelain", "--untracked-files=all")
    initial_errors = repository_state_errors(
        expected_head=context.identity.head_sha,
        actual_head=initial_head,
        porcelain=initial_porcelain,
    )
    if initial_errors:
        report = build_report(
            identity=context.identity,
            changed_paths=context.changed_paths,
            selection=selection,
            results=(),
            final_head=initial_head,
            final_porcelain=initial_porcelain,
            complete=False,
        )
        write_report(report_path, report)
        for error in initial_errors:
            print(error)
        return 2

    print(f"Local quality gates: {context.identity.head_sha}", flush=True)
    print(f"Base merge point: {context.identity.merge_base_sha}", flush=True)
    results: tuple[GateResult, ...] = ()

    def checkpoint(current: tuple[GateResult, ...]) -> None:
        nonlocal results
        results = current
        latest = current[-1]
        print(f"[{latest.status}] {latest.id} ({latest.duration_seconds:.3f}s)", flush=True)
        current_head = _git(REPO_ROOT, "rev-parse", "HEAD")
        current_porcelain = _git(REPO_ROOT, "status", "--porcelain", "--untracked-files=all")
        write_report(
            report_path,
            build_report(
                identity=context.identity,
                changed_paths=context.changed_paths,
                selection=selection,
                results=current,
                final_head=current_head,
                final_porcelain=current_porcelain,
                complete=False,
            ),
        )
        state_errors = repository_state_errors(
            expected_head=context.identity.head_sha,
            actual_head=current_head,
            porcelain=current_porcelain,
        )
        if state_errors:
            raise RuntimeError("; ".join(state_errors))

    try:
        execution_gates = tuple(
            gate for gate in gates if gate.id != "postgres-test-database-cleanup"
        )
        results = execute_gate_plan(
            execution_gates,
            repo_root=REPO_ROOT,
            log_dir=log_dir,
            on_result=checkpoint,
        )
    except (KeyboardInterrupt, RuntimeError) as exc:
        print(f"Local quality gates interrupted: {exc}", flush=True)

    cleanup_gate = next(gate for gate in gates if gate.id == "postgres-test-database-cleanup")
    cleanup_result = execute_gate_plan(
        (cleanup_gate,),
        repo_root=REPO_ROOT,
        log_dir=log_dir,
    )
    results = (*results, *cleanup_result)
    latest_cleanup = cleanup_result[-1]
    print(
        f"[{latest_cleanup.status}] {latest_cleanup.id} ({latest_cleanup.duration_seconds:.3f}s)",
        flush=True,
    )

    final_head = _git(REPO_ROOT, "rev-parse", "HEAD")
    final_porcelain = _git(REPO_ROOT, "status", "--porcelain", "--untracked-files=all")
    report = build_report(
        identity=context.identity,
        changed_paths=context.changed_paths,
        selection=selection,
        results=results,
        final_head=final_head,
        final_porcelain=final_porcelain,
        complete=len(results) == len(gates),
    )
    write_report(report_path, report)
    print(f"Report: {report_path}", flush=True)
    return 0 if report["authoritative"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
