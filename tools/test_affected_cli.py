#!/usr/bin/env python3
"""Mechanical import-graph affected test selector (``tools/test-affected``).

Computes affected Python and web test files from an AST/ES import graph since
``BASE`` (default: ``git merge-base origin/main HEAD``) plus local working-tree
edits. Never uses hand-written file-to-test maps; falls back to the full suite
when root configuration, lockfiles, shared fixtures, or core gate tooling change.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from collections import defaultdict, deque
from collections.abc import Sequence
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    EXIT_FAIL,
    EXIT_PASS,
    git_repo_root,
    git_status_dirty,
    git_text,
    run_git,
)
from tools.test_cli import (  # noqa: E402
    _discover_python_tests,
    _discover_web_tests,
)
from tools.test_cli import (  # noqa: E402
    main as test_main,
)

FULL_FALLBACK_EXACT = frozenset(
    {
        "pyproject.toml",
        "uv.lock",
        "justfile",
        "web/package.json",
        "web/package-lock.json",
        "web/tsconfig.json",
        "web/vite.config.ts",
        "web/vitest.config.ts",
        "web/eslint.config.js",
        "web/budgets.json",
        "web/requirements.json",
        "web/test/helpers.ts",
        "openspec/specs/agentic-ci/spec.md",
        ".github/workflows/ci.yml",
    }
)
FULL_FALLBACK_PREFIXES = (
    "tools/",
    "src/test/fixtures/",
    "web/fixtures/",
    "compatibility/",
    "staging/",
)

_TS_IMPORT_RE = re.compile(
    r"""(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]|import\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)


def _is_full_fallback_path(rel_path: str) -> bool:
    return (
        rel_path in FULL_FALLBACK_EXACT
        or rel_path.startswith(FULL_FALLBACK_PREFIXES)
        or Path(rel_path).name == "conftest.py"
    )


def _python_module_names(rel_path: str) -> list[str]:
    """Return dotted module names by which ``rel_path`` may be imported."""
    p = Path(rel_path)
    if p.suffix != ".py":
        return []
    candidates: list[str] = []
    for prefix in ("src/", ""):
        if prefix and rel_path.startswith(prefix):
            sub = Path(rel_path.removeprefix(prefix)).with_suffix("")
        elif not prefix:
            sub = p.with_suffix("")
        else:
            continue
        parts = list(sub.parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            candidates.append(".".join(parts))
    return candidates


def _build_python_reverse_graph(
    repo: Path, *, extra_paths: Sequence[str] = ()
) -> dict[str, set[str]]:
    """Build mechanical ``dependency_file -> {importing_files}`` via ``ast.parse``."""
    py_files: list[str] = []
    for root_name in ("src", "tools", "scripts", "tests"):
        root = repo / root_name
        if root.is_dir():
            for path in sorted(root.rglob("*.py")):
                if path.is_file():
                    py_files.append(path.relative_to(repo).as_posix())

    mod_to_file: dict[str, str] = {}
    # Seed module lookup with both live and deleted changed .py paths so tests importing
    # a deleted module remain linked to it in the reverse dependency graph.
    for rel in [*extra_paths, *py_files]:
        if rel.endswith(".py"):
            for mod in _python_module_names(rel):
                mod_to_file[mod] = rel

    reverse: dict[str, set[str]] = defaultdict(set)
    for rel in py_files:
        full = repo / rel
        try:
            tree = ast.parse(full.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            continue

        # Compute current package parts for relative imports.
        mod_names = _python_module_names(rel)
        pkg_parts = (
            mod_names[0].split(".")
            if rel.endswith("__init__.py")
            else (mod_names[0].split(".")[:-1] if mod_names else [])
        )

        imported_mods: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_mods.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    up = node.level - 1
                    base = pkg_parts[: len(pkg_parts) - up] if up <= len(pkg_parts) else []
                    base_mod = ".".join([*base, *(node.module.split(".") if node.module else [])])
                else:
                    base_mod = node.module or ""
                if base_mod:
                    imported_mods.add(base_mod)
                for alias in node.names:
                    if base_mod:
                        imported_mods.add(f"{base_mod}.{alias.name}")

        for mod in imported_mods:
            parts = mod.split(".")
            for i in range(len(parts), 0, -1):
                prefix = ".".join(parts[:i])
                target = mod_to_file.get(prefix)
                if target and target != rel:
                    reverse[target].add(rel)
                    break

    # Link thin executable wrappers under tools/ to their corresponding *_cli.py modules.
    for wrapper in (
        "gate",
        "land",
        "watch-main",
        "test",
        "test-affected",
        "stage",
        "package",
        "verify-release",
    ):
        cli_rel = f"tools/{wrapper.replace('-', '_')}_cli.py"
        wrap_rel = f"tools/{wrapper}"
        if (repo / cli_rel).is_file() and (repo / wrap_rel).is_file():
            reverse[wrap_rel].add(cli_rel)
            reverse[cli_rel].add(wrap_rel)

    return reverse


def _resolve_ts_relative(
    repo: Path,
    importer_rel: str,
    spec: str,
    *,
    extra_files: frozenset[str] = frozenset(),
) -> str | None:
    if not spec.startswith("."):
        return None
    base = (repo / importer_rel).parent / spec
    candidates = [
        base,
        Path(f"{base}.ts"),
        Path(f"{base}.tsx"),
        Path(f"{base}.js"),
        Path(f"{base}.mjs"),
        base.with_suffix(".ts"),
        base.with_suffix(".tsx"),
        base.with_suffix(".js"),
        base.with_suffix(".mjs"),
        base / "index.ts",
        base / "index.tsx",
        base / "index.js",
    ]
    repo_resolved = repo.resolve()
    seen: set[Path] = set()
    for cand in candidates:
        resolved = cand.resolve(strict=False)
        if resolved in seen:
            continue
        seen.add(resolved)
        try:
            rel = resolved.relative_to(repo_resolved).as_posix()
        except ValueError:
            continue
        if resolved.is_file() or rel in extra_files:
            return rel
    return None


def _build_web_reverse_graph(
    repo: Path, *, extra_paths: Sequence[str] = ()
) -> dict[str, set[str]]:
    """Build mechanical ``web_file -> {importing_web_files}`` via ES import parsing."""
    reverse: dict[str, set[str]] = defaultdict(set)
    web_root = repo / "web"
    if not web_root.is_dir():
        return reverse

    extra_files = frozenset(
        p
        for p in extra_paths
        if p.startswith("web/") and Path(p).suffix in {".ts", ".tsx", ".js", ".mjs"}
    )
    web_files: list[str] = []
    for sub in ("src", "test", "tools"):
        sub_dir = web_root / sub
        if sub_dir.is_dir():
            for path in sorted(sub_dir.rglob("*")):
                if path.is_file() and path.suffix in {".ts", ".tsx", ".js", ".mjs"}:
                    web_files.append(path.relative_to(repo).as_posix())

    for rel in web_files:
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        for match in _TS_IMPORT_RE.finditer(text):
            spec = match.group(1) or match.group(2) or ""
            target = _resolve_ts_relative(repo, rel, spec, extra_files=extra_files)
            if target and target != rel:
                reverse[target].add(rel)

    return reverse


def _resolve_base_ref(repo: Path, explicit_base: str | None) -> str:
    if explicit_base:
        return git_text(repo, ["rev-parse", "--verify", explicit_base])
    for candidate in ("origin/main", "main"):
        proc = run_git(repo, ["merge-base", candidate, "HEAD"], check=False)
        if proc.returncode == 0:
            val = proc.stdout.decode("utf-8", errors="replace").strip()
            if val:
                return val
    return git_text(repo, ["rev-parse", "--verify", "HEAD"])


def _collect_changed_files(repo: Path, base_sha: str) -> list[str]:
    changed: set[str] = set()
    # Committed changes since base_sha.
    diff_raw = run_git(repo, ["diff", "--name-only", "-z", base_sha, "HEAD"]).stdout
    for item in diff_raw.split(b"\0"):
        if item:
            changed.add(item.decode("utf-8", errors="replace"))
    # Uncommitted & untracked local working-tree changes.
    for line in git_status_dirty(repo):
        path_part = line[3:].strip()
        if " -> " in path_part:
            old_p, new_p = path_part.split(" -> ", 1)
            changed.add(old_p.strip())
            changed.add(new_p.strip())
        elif path_part:
            changed.add(path_part)
    return sorted(changed)


def select_affected_tests(repo: Path, *, base: str | None = None) -> dict[str, object]:
    """Compute affected test files mechanically without any hand-written mapping."""
    base_sha = _resolve_base_ref(repo, base)
    changed_files = _collect_changed_files(repo, base_sha)
    all_py_tests = _discover_python_tests(repo)
    all_web_tests = _discover_web_tests(repo)
    all_tests = sorted(set(all_py_tests + all_web_tests))

    fallback_reasons = [f for f in changed_files if _is_full_fallback_path(f)]
    if fallback_reasons:
        return {
            "base": base_sha,
            "changed_files": changed_files,
            "fallback_full": True,
            "fallback_reasons": fallback_reasons,
            "selected_tests": all_tests,
        }

    py_rev = _build_python_reverse_graph(repo, extra_paths=changed_files)
    web_rev = _build_web_reverse_graph(repo, extra_paths=changed_files)
    combined_rev: dict[str, set[str]] = defaultdict(set)
    for graph in (py_rev, web_rev):
        for src, dependents in graph.items():
            combined_rev[src].update(dependents)

    # BFS over reverse dependency graph starting from every changed file.
    visited: set[str] = set()
    queue: deque[str] = deque(changed_files)
    while queue:
        node = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        for dependent in combined_rev.get(node, ()):
            if dependent not in visited:
                queue.append(dependent)

    all_test_set = set(all_tests)
    selected = sorted(f for f in visited if f in all_test_set)
    return {
        "base": base_sha,
        "changed_files": changed_files,
        "fallback_full": False,
        "fallback_reasons": [],
        "selected_tests": selected,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Graph-based affected test selector")
    parser.add_argument("base", nargs="?", default=None, help="Base ref (default: merge-base main)")
    parser.add_argument(
        "--dry-run",
        "--list",
        dest="dry_run",
        action="store_true",
        help="Print selected test plan as JSON without executing tests",
    )
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument("--venv", type=Path, default=None, help="Explicit Python virtualenv")
    parser.add_argument(
        "--web-node-modules", type=Path, default=None, help="Explicit web/node_modules path"
    )
    return parser.parse_args(argv)


def run_test_affected(args: argparse.Namespace) -> int:
    start_dir = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
    try:
        repo = git_repo_root(start_dir)
    except Exception as exc:
        print(f"FAIL: cannot resolve git repository: {exc}", file=sys.stderr)
        return EXIT_FAIL

    plan = select_affected_tests(repo, base=args.base)
    if args.dry_run:
        print(json.dumps(plan, indent=2, sort_keys=True))
        return EXIT_PASS

    selected = plan["selected_tests"]
    assert isinstance(selected, list)
    if not selected:
        print("AFFECTED_SUMMARY: status=NO_AFFECTED_TESTS selected=0")
        return EXIT_PASS

    test_argv: list[str] = ["--repo", str(repo)]
    if args.venv is not None:
        test_argv.extend(["--venv", str(args.venv)])
    if args.web_node_modules is not None:
        test_argv.extend(["--web-node-modules", str(args.web_node_modules)])
    for rel in selected:
        test_argv.extend(["--file", str(rel)])
    return test_main(test_argv)


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_test_affected(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
