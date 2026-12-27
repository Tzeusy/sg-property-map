#!/usr/bin/env python3
"""Fast targeted edit-loop test runner (``tools/test`` / ``just test``).

Runs targeted Python (pytest) and/or web (Vitest) test files with strict
summary cross-checking. Fails closed whenever a filter matches zero files or
executes zero test cases, or when any test is skipped or fails.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    GateFailureError,
    clean_git_env,
    git_repo_root,
    git_worktrees,
    judge_pytest_junit,
    judge_vitest_json,
    scan_hidden_tests,
    web_dep_allowlist,
)


def _locate_venv(repo: Path, explicit: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit.resolve())
    else:
        uv_env = os.environ.get("UV_PROJECT_ENVIRONMENT")
        if uv_env:
            candidates.append(Path(uv_env).expanduser().resolve())
        candidates.append((repo / ".venv").resolve())
        try:
            for wt in git_worktrees(repo):
                cand = (wt / ".venv").resolve()
                if cand not in candidates:
                    candidates.append(cand)
        except (subprocess.CalledProcessError, OSError):
            pass
    for cand in candidates:
        if (cand / "bin" / "python").is_file():
            return cand
    return None


def _locate_web_modules(repo: Path, explicit: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit is not None:
        candidates.append(explicit.resolve())
    else:
        candidates.append((repo / "web" / "node_modules").resolve())
        try:
            for wt in git_worktrees(repo):
                cand = (wt / "web" / "node_modules").resolve()
                if cand not in candidates:
                    candidates.append(cand)
        except (subprocess.CalledProcessError, OSError):
            pass
    for cand in candidates:
        if (cand / ".package-lock.json").is_file():
            return cand
    return None


def _prepare_web_run_dir(
    repo: Path, modules: Path, work: Path, *, py_bin: Path | None
) -> Path:
    """Return a runnable ``web`` directory with ``node_modules`` and synthetic city ready.

    Uses ``repo/web`` directly when both ``node_modules/vitest`` and any required
    synthetic city fixture (``.out/city/manifest.json``) already exist. Otherwise
    stages a lightweight symlink view inside ``work/web`` without mutating ``repo``.
    """
    web_dir = repo / "web"
    needs_city = (web_dir / "fixtures" / "city").is_dir() and (
        repo / "src" / "main" / "home_products"
    ).is_dir()
    has_local_nm = (web_dir / "node_modules" / "vitest" / "vitest.mjs").is_file()
    has_local_city = (web_dir / ".out" / "city" / "manifest.json").is_file()
    if has_local_nm and (not needs_city or has_local_city):
        return web_dir

    view = work / "web"
    view.mkdir(parents=True, exist_ok=True)
    for entry in sorted(web_dir.iterdir()):
        if entry.name in {"node_modules", ".out"}:
            continue
        if entry.name == "test" and entry.is_dir():
            # Copy test files (not symlink) so Node's realpath import.meta.dirname
            # resolves `../.out/city` and `../node_modules` inside `work/web`.
            shutil.copytree(entry, view / entry.name)
        else:
            os.symlink(entry.resolve(), view / entry.name)

    if needs_city:
        if has_local_city:
            os.symlink((web_dir / ".out").resolve(), view / ".out")
        elif py_bin is not None:
            city_out = view / ".out" / "city"
            city_env = clean_git_env(
                {"PYTHONPATH": str(repo / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
            )
            city_proc = subprocess.run(
                [
                    str(py_bin),
                    "-m",
                    "main.home_products",
                    "--source",
                    str(web_dir / "fixtures" / "city"),
                    "--buildings",
                    str(web_dir / "fixtures" / "city" / "buildings.geojson"),
                    "--out",
                    str(city_out),
                    "--as-of",
                    "2026-07-21",
                ],
                cwd=str(repo),
                env=city_env,
                capture_output=True,
                text=True,
                check=False,
                close_fds=True,
            )
            if city_proc.returncode != 0:
                detail = (city_proc.stderr or city_proc.stdout).strip()
                raise GateFailureError(
                    f"failed building synthetic city for web tests:\n{detail}"
                )

    nm_dir = view / "node_modules"
    nm_dir.mkdir(parents=True, exist_ok=True)
    web_lock = web_dir / "package-lock.json"
    if web_lock.is_file():
        allowlist = web_dep_allowlist(web_lock)
        entries = sorted(e for e in allowlist if e not in {".vite", ".vite-temp"})
    else:
        entries = sorted(p.name for p in modules.iterdir() if p.name not in {".vite", ".vite-temp"})
    for rel_entry in entries:
        src = modules / rel_entry
        if not src.exists():
            continue
        dst = nm_dir / rel_entry
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() and not dst.is_symlink():
            os.symlink(src.resolve(), dst)
    return view


def _print_vitest_diagnostics(
    proc: subprocess.CompletedProcess[str], json_path: Path
) -> None:
    if proc.stdout:
        print(proc.stdout.rstrip())
    if proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr)
    if not json_path.is_file():
        return
    try:
        report = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    for suite in report.get("testResults", []):
        if suite.get("status") == "failed":
            msg = str(suite.get("message", "")).strip()
            if msg:
                print(f"vitest suite {suite.get('name', '')}: {msg}", file=sys.stderr)
            for assertion in suite.get("assertionResults", []):
                if assertion.get("status") == "failed":
                    fmsgs = assertion.get("failureMessages") or []
                    detail = "\n".join(str(m) for m in fmsgs).strip()
                    print(
                        f"vitest failed {assertion.get('fullName', '')}: {detail}",
                        file=sys.stderr,
                    )


def _judge_filtered_vitest_json(
    json_path: Path,
    exit_code: int,
    *,
    repo: Path,
    web_targets: Sequence[str],
) -> tuple[int, bool]:
    """Judge a ``vitest -t <expr>`` run cleanly.

    Returns ``(passed_tests, zero_match_only)``. Allows Vitest's ``-t``-deselected
    skipped assertions while still rejecting any source-level skip/only/retry
    directives and any failed test or suite.
    """
    hidden = scan_hidden_tests(repo, is_full_repo=False)
    target_set = set(web_targets)
    relevant_hidden = [p for p in hidden if any(t in p for t in target_set)]
    if relevant_hidden:
        raise GateFailureError(
            "vitest -t refused due to source-level hidden/skipped test directive(s): "
            + "; ".join(relevant_hidden[:5])
        )
    if not json_path.is_file():
        raise GateFailureError(f"vitest: missing JSON report (exit={exit_code})")
    try:
        report = json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GateFailureError(f"vitest: unreadable JSON report: {exc}") from exc

    failed_tests = int(report.get("numFailedTests", 0))
    failed_suites = int(report.get("numFailedTestSuites", 0))
    passed_tests = int(report.get("numPassedTests", 0))
    if failed_tests > 0 or failed_suites > 0:
        raise GateFailureError(
            f"vitest -t failed: passed={passed_tests}, failed_tests={failed_tests}, "
            f"failed_suites={failed_suites}, exit={exit_code}"
        )
    for suite in report.get("testResults", []):
        if suite.get("status") == "failed":
            raise GateFailureError(
                f"vitest -t suite failed: {suite.get('name', 'unknown')} (exit={exit_code})"
            )
        for assertion in suite.get("assertionResults", []):
            if assertion.get("status") == "failed":
                raise GateFailureError(
                    f"vitest -t assertion failed: {assertion.get('fullName', 'unknown')}"
                )
    if passed_tests < 1:
        return 0, True
    if exit_code != 0 or not bool(report.get("success", False)):
        raise GateFailureError(
            f"vitest -t non-zero exit={exit_code} or success={report.get('success')!r}"
        )
    return passed_tests, False


def _discover_python_tests(repo: Path) -> list[str]:
    is_full = (repo / "src" / "main" / "home_products").is_dir()
    if is_full:
        found = sorted(
            p.relative_to(repo).as_posix()
            for p in (repo / "src" / "test").glob("test_agentic_ci_*.py")
            if p.is_file()
        )
        for fixed in (
            "src/test/test_home_products.py",
            "src/test/test_map_assets.py",
            "src/test/test_ci_quality_gates.py",
            "src/test/test_project_shape.py",
            "src/test/test_openspec_traceability.py",
        ):
            if (repo / fixed).is_file():
                found.append(fixed)
        return sorted(set(found))

    found_synth: list[str] = []
    for sub in ("src/test", "tests"):
        root = repo / sub
        if root.is_dir():
            for p in sorted(root.rglob("test_*.py")):
                if p.is_file():
                    found_synth.append(p.relative_to(repo).as_posix())
    return sorted(set(found_synth))


def _discover_web_tests(repo: Path) -> list[str]:
    web_test = repo / "web" / "test"
    if not web_test.is_dir():
        return []
    return sorted(
        p.relative_to(repo).as_posix() for p in web_test.rglob("*.test.ts") if p.is_file()
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Fast targeted edit-loop test runner")
    parser.add_argument(
        "filter",
        nargs="?",
        default=None,
        help="File path substring or test-name filter",
    )
    parser.add_argument(
        "--file",
        dest="files",
        action="append",
        default=[],
        help="Explicit relative test file to execute (repeatable)",
    )
    parser.add_argument("--python-only", action="store_true", help="Run Python tests only")
    parser.add_argument("--web-only", action="store_true", help="Run web Vitest tests only")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("--venv", type=Path, default=None, help="Explicit Python virtualenv")
    parser.add_argument(
        "--web-node-modules", type=Path, default=None, help="Explicit web/node_modules path"
    )
    return parser.parse_args(argv)


def _python_has_pytest(py_bin: Path) -> bool:
    return (
        subprocess.run(
            [str(py_bin), "-c", "import pytest"],
            capture_output=True,
            check=False,
            close_fds=True,
        ).returncode
        == 0
    )


def run_test(args: argparse.Namespace) -> int:
    start_dir = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
    try:
        repo = git_repo_root(start_dir)
    except Exception:
        repo = start_dir

    all_py = [] if args.web_only else _discover_python_tests(repo)
    all_web = [] if args.python_only else _discover_web_tests(repo)

    py_targets: list[str] = []
    web_targets: list[str] = []
    py_k_expr: str | None = None
    web_t_expr: str | None = None

    if args.files:
        for raw_f in args.files:
            rel = Path(raw_f).as_posix().lstrip("./")
            full = repo / rel
            if not full.is_file():
                print(f"FAIL: requested test file does not exist: {rel}", file=sys.stderr)
                print("TEST_SUMMARY: status=FAIL files=0 tests=0 failed=1")
                return EXIT_FAIL
            if rel.endswith(".py"):
                py_targets.append(rel)
            elif rel.endswith(".test.ts"):
                web_targets.append(rel)
            else:
                print(f"FAIL: unrecognized test file extension: {rel}", file=sys.stderr)
                print("TEST_SUMMARY: status=FAIL files=0 tests=0 failed=1")
                return EXIT_FAIL
    elif args.filter:
        needle = args.filter.lower()
        py_targets = [f for f in all_py if needle in f.lower()]
        web_targets = [f for f in all_web if needle in f.lower()]
        if not py_targets and not web_targets:
            # Fall back to expression matching (-k / -t) while still requiring >=1 executed test.
            py_targets = list(all_py)
            web_targets = list(all_web)
            py_k_expr = args.filter
            web_t_expr = args.filter
    else:
        py_targets = list(all_py)
        web_targets = list(all_web)

    if not py_targets and not web_targets:
        print(f"FAIL: filter {args.filter!r} matched zero test files", file=sys.stderr)
        print("TEST_SUMMARY: status=FAIL files=0 tests=0 failed=1")
        return EXIT_FAIL

    work = Path(tempfile.mkdtemp(prefix="agentic-ci-test-")).resolve()
    total_files = 0
    total_tests = 0
    failures: list[str] = []

    try:
        if py_targets:
            venv = _locate_venv(repo, args.venv)
            py_bin: Path | None = None
            if venv is not None and _python_has_pytest(venv / "bin" / "python"):
                py_bin = venv / "bin" / "python"
            elif _python_has_pytest(Path(sys.executable)):
                py_bin = Path(sys.executable)
            if py_bin is None:
                print("PREREQ: no Python environment with pytest available", file=sys.stderr)
                return EXIT_PREREQ

            py_env = clean_git_env(
                {
                    "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                }
            )
            if (repo / "src").is_dir():
                py_env["PYTHONPATH"] = str(repo / "src")
            else:
                py_env["PYTHONPATH"] = str(repo)

            if py_k_expr:
                junit_file = work / "pytest.xml"
                cmd = [
                    str(py_bin),
                    "-m",
                    "pytest",
                    "-q",
                    "-o",
                    "addopts=",
                    "-p",
                    "no:cacheprovider",
                    f"--junitxml={junit_file}",
                    "-k",
                    py_k_expr,
                    *py_targets,
                ]
                proc = subprocess.run(
                    cmd,
                    cwd=str(repo),
                    env=py_env,
                    capture_output=True,
                    text=True,
                    check=False,
                    close_fds=True,
                )
                if proc.stdout:
                    print(proc.stdout.rstrip())
                if proc.stderr:
                    print(proc.stderr.rstrip(), file=sys.stderr)
                try:
                    ev = judge_pytest_junit(junit_file, ",".join(py_targets), proc.returncode)
                    total_files += len(py_targets)
                    total_tests += int(ev["tests_run"])
                except GateFailureError as exc:
                    # If expression filter matched in web only, only fail when total_tests == 0.
                    if web_targets and proc.returncode == 5:
                        pass
                    else:
                        failures.append(str(exc))
            else:
                # Run per file so every targeted Python file MUST execute >=1 test case.
                for idx, rel_file in enumerate(py_targets):
                    junit_file = work / f"pytest-{idx}.xml"
                    cmd = [
                        str(py_bin),
                        "-m",
                        "pytest",
                        "-q",
                        "-o",
                        "addopts=",
                        "-p",
                        "no:cacheprovider",
                        f"--junitxml={junit_file}",
                        rel_file,
                    ]
                    proc = subprocess.run(
                        cmd,
                        cwd=str(repo),
                        env=py_env,
                        capture_output=True,
                        text=True,
                        check=False,
                        close_fds=True,
                    )
                    if proc.stdout:
                        print(proc.stdout.rstrip())
                    if proc.stderr:
                        print(proc.stderr.rstrip(), file=sys.stderr)
                    try:
                        ev = judge_pytest_junit(junit_file, rel_file, proc.returncode)
                        total_files += 1
                        total_tests += int(ev["tests_run"])
                    except GateFailureError as exc:
                        failures.append(str(exc))

        if web_targets:
            node_bin = shutil.which("node")
            modules = _locate_web_modules(repo, args.web_node_modules)
            if not node_bin or modules is None:
                print(
                    "PREREQ: missing node or web/node_modules for Vitest execution "
                    "(run `npm --prefix web ci`)",
                    file=sys.stderr,
                )
                return EXIT_PREREQ

            vitest_bin = modules / "vitest" / "vitest.mjs"
            if not vitest_bin.is_file():
                print(
                    f"PREREQ: missing vitest at {vitest_bin} (run `npm --prefix web ci`)",
                    file=sys.stderr,
                )
                return EXIT_PREREQ

            venv_for_web = _locate_venv(repo, args.venv)
            web_py_bin = (
                venv_for_web / "bin" / "python"
                if venv_for_web is not None
                else Path(sys.executable)
            )
            try:
                web_run_dir = _prepare_web_run_dir(repo, modules, work, py_bin=web_py_bin)
            except GateFailureError as exc:
                failures.append(str(exc))
                web_run_dir = None

            if web_run_dir is not None:
                run_vitest_bin = web_run_dir / "node_modules" / "vitest" / "vitest.mjs"
                if not run_vitest_bin.is_file():
                    print(
                        "PREREQ: web/node_modules missing vitest; run `npm --prefix web ci`",
                        file=sys.stderr,
                    )
                    return EXIT_PREREQ

                vitest_json = work / "vitest.json"
                rel_from_web = [t.removeprefix("web/") for t in web_targets]
                cmd = [
                    node_bin,
                    str(run_vitest_bin),
                    "run",
                    "--retry=0",
                    "--reporter=json",
                    f"--outputFile={vitest_json}",
                    *rel_from_web,
                ]
                if web_t_expr:
                    cmd.extend(["-t", web_t_expr])
                proc = subprocess.run(
                    cmd,
                    cwd=str(web_run_dir),
                    env=clean_git_env(),
                    capture_output=True,
                    text=True,
                    check=False,
                    close_fds=True,
                )
                if web_t_expr:
                    try:
                        passed_n, zero_match = _judge_filtered_vitest_json(
                            vitest_json,
                            proc.returncode,
                            repo=repo,
                            web_targets=web_targets,
                        )
                        if passed_n > 0:
                            total_files += len(web_targets)
                            total_tests += passed_n
                        elif zero_match and total_tests == 0:
                            _print_vitest_diagnostics(proc, vitest_json)
                            failures.append(f"filter {args.filter!r} matched zero web tests")
                    except GateFailureError as exc:
                        _print_vitest_diagnostics(proc, vitest_json)
                        failures.append(str(exc))
                else:
                    try:
                        ev = judge_vitest_json(vitest_json, web_targets, proc.returncode)
                        total_files += len(web_targets)
                        total_tests += int(ev["tests_run"])
                    except GateFailureError as exc:
                        _print_vitest_diagnostics(proc, vitest_json)
                        failures.append(str(exc))

        if total_tests < 1 and not failures:
            failures.append(f"filter {args.filter!r} executed zero test cases")

        if failures:
            for msg in failures:
                print(f"FAILURE: {msg}", file=sys.stderr)
            print(
                f"TEST_SUMMARY: status=FAIL files={total_files} "
                f"tests={total_tests} failed={len(failures)}"
            )
            return EXIT_FAIL

        print(f"TEST_SUMMARY: status=PASS files={total_files} tests={total_tests} failed=0")
        return EXIT_PASS
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_test(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
