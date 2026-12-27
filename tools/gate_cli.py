#!/usr/bin/env python3
"""Hermetic committed-tree gate for property-agent.

Judges one commit strictly from its committed git objects (direct tree/blob
extraction, immune to ``export-ignore``), offline inside a selective read-only
``bwrap`` sandbox (zero ``/home`` mount, ``--tmpfs /dev/shm``, ``--remount-ro /``,
``--unshare-net``), with a sanitized ``.venv-ro``, neutral ``.dep-ro/node_modules``,
curated host-tool PATH, structural guards, and three-layer clone-local reuse.

Exit codes:
  0 — PASS (all checks and tests verified; summary agrees)
  1 — FAIL (repository failure, dirty tree, submodule, hidden test, or FLAKY)
  2 — PREREQ (missing/drifted host tool, sandbox, or offline dependency cache)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import dataclasses
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    DEFAULT_BUDGET_SECONDS,
    DEFAULT_PER_FILE_TIMEOUT_S,
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    CacheStore,
    CuratedTools,
    FlakyDetectedError,
    GateFailureError,
    HostPrereqError,
    build_curated_tool_path,
    check_agentic_ci_trace,
    check_documentation_integrity,
    check_module_dependency_direction,
    compute_gate_cache_digest,
    compute_runtime_tools_digest,
    expand_declared_inputs,
    export_committed_tree,
    find_chromium_binaries,
    find_submodules_in_commit,
    format_gate_summary,
    git_common_dir,
    git_repo_root,
    git_status_dirty,
    git_text,
    git_worktrees,
    in_verified_sandbox,
    judge_journeys_json,
    judge_pytest_junit,
    judge_vitest_json,
    parse_test_reuse_declaration,
    run_git,
    sanitized_gate_env,
    scan_hidden_tests,
    sha256_file,
    web_dep_allowlist,
)

BASE_OS_PREFIXES = (
    Path("/usr"),
    Path("/bin"),
    Path("/sbin"),
    Path("/lib"),
    Path("/lib64"),
    Path("/etc"),
    Path("/opt"),
)

EXECUTABLE_TOOL_SCRIPTS = (
    "tools/gate",
    "tools/land",
    "tools/watch-main",
    "tools/test",
    "tools/test-affected",
    "tools/stage",
    "tools/package",
    "tools/verify-release",
)


@dataclasses.dataclass
class SandboxMounts:
    """Explicit read-only host mounts exposed to ``bwrap`` (never mounting ``/home``)."""

    bwrap_bin: Path
    curated_dir: Path
    curated_ro_mounts: list[tuple[Path, Path]]
    venv_ro_dir: Path | None = None
    venv_site_packages_src: Path | None = None
    venv_site_packages_dst: Path | None = None
    venv_base_prefix: Path | None = None
    venv_extra_bins: list[tuple[Path, Path]] = dataclasses.field(default_factory=list)
    dep_modules_src: Path | None = None
    dep_modules_dst: Path | None = None
    playwright_src: Path | None = None
    playwright_dst: Path | None = None


def _real_host_home() -> Path:
    return Path(os.environ.get("HOME") or Path.home()).resolve()


def _resolve_playwright_browsers_path() -> Path | None:
    explicit = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if explicit:
        candidate = Path(explicit).expanduser().resolve()
        if candidate.is_dir():
            return candidate
        return None
    default = _real_host_home() / ".cache" / "ms-playwright"
    if default.is_dir():
        return default
    return None


def _is_under_base_os(path: Path) -> bool:
    resolved = path.resolve(strict=False)
    return any(resolved == prefix or resolved.is_relative_to(prefix) for prefix in BASE_OS_PREFIXES)


def _curated_tool_ro_mounts(curated: CuratedTools) -> list[tuple[Path, Path]]:
    """Compute minimal read-only mounts for curated host tools located outside OS prefixes."""
    mounts: dict[Path, Path] = {}
    for name, canonical in curated.resolved.items():
        if _is_under_base_os(canonical):
            continue
        # Node/npm toolchains need their sibling bin/ and lib/ prefix (e.g., nvm version dir).
        if name in {"node", "npm"} or "node_modules" in canonical.parts:
            prefix = canonical.parent
            while prefix.parent != prefix:
                if (prefix / "bin" / "node").exists():
                    break
                prefix = prefix.parent
            if (prefix / "bin" / "node").exists():
                mounts[prefix] = prefix
                continue
        mounts[canonical] = canonical
    return sorted(mounts.items(), key=lambda pair: str(pair[0]))


def _bwrap_os_base_args(bwrap_bin: Path) -> list[str]:
    """Selective read-only OS mounts (no ``/home``, no host ``/dev/shm``, no ``/run/netns``)."""
    return [
        str(bwrap_bin),
        "--ro-bind",
        "/usr",
        "/usr",
        "--ro-bind-try",
        "/bin",
        "/bin",
        "--ro-bind-try",
        "/sbin",
        "/sbin",
        "--ro-bind-try",
        "/lib",
        "/lib",
        "--ro-bind-try",
        "/lib64",
        "/lib64",
        "--ro-bind",
        "/etc",
        "/etc",
        "--ro-bind-try",
        "/opt",
        "/opt",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/dev/shm",
        "--tmpfs",
        "/tmp",
        "--tmpfs",
        "/run",
    ]


def _probe_bwrap(bwrap_bin: Path) -> None:
    if in_verified_sandbox():
        return
    try:
        proc = subprocess.run(
            [
                *_bwrap_os_base_args(bwrap_bin),
                "--remount-ro",
                "/",
                "--unshare-net",
                "--die-with-parent",
                "--",
                "/bin/true",
            ],
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
            close_fds=True,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HostPrereqError(f"bwrap offline sandbox probe failed: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise HostPrereqError(f"bwrap offline sandbox unavailable: {detail}")


def _is_editable_or_external_site_entry(entry: Path, venv_root: Path) -> bool:
    """Return True for editable hooks or ``.pth`` files pointing outside ``venv_root``."""
    name = entry.name
    if name.startswith(("_editable_", "__editable__")):
        return True
    if name.startswith("property_agent") and name.endswith(".dist-info"):
        return True
    if name.endswith(".pth"):
        try:
            text = entry.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return True
        venv_resolved = venv_root.resolve()
        for raw_line in text.splitlines():
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("import "):
                continue
            candidate = Path(stripped)
            if candidate.is_absolute():
                try:
                    candidate.resolve(strict=False).relative_to(venv_resolved)
                except ValueError:
                    return True
    return False


def _prepare_sanitized_venv(
    venv_dir: Path, work_dir: Path
) -> tuple[Path, Path, Path, Path | None, list[tuple[Path, Path]]]:
    """Construct a sanitized read-only venv view excluding editable ``.pth`` links.

    Returns ``(venv_ro_dir, site_packages_src, site_packages_dst, base_prefix, extra_bins)``.
    """
    venv_resolved = venv_dir.resolve()
    pyvenv_cfg = venv_resolved / "pyvenv.cfg"
    if not pyvenv_cfg.is_file():
        raise HostPrereqError(f"virtual environment at {venv_dir} is missing pyvenv.cfg")

    site_candidates = sorted((venv_resolved / "lib").glob("python*/site-packages"))
    if not site_candidates:
        raise HostPrereqError(f"virtual environment at {venv_dir} has no lib/python*/site-packages")
    site_packages_src = site_candidates[0]
    py_ver_name = site_packages_src.parent.name

    raw_python = venv_resolved / "bin" / "python"
    if not raw_python.is_file():
        raise HostPrereqError(f"virtual environment at {venv_dir} is missing bin/python")
    resolved_python = raw_python.resolve(strict=True)
    base_bin = resolved_python.parent
    base_prefix = base_bin.parent

    venv_ro_dir = work_dir / ".venv-ro"
    venv_ro_bin = venv_ro_dir / "bin"
    venv_ro_site = venv_ro_dir / "lib" / py_ver_name / "site-packages"
    venv_ro_bin.mkdir(parents=True, exist_ok=True)
    venv_ro_site.mkdir(parents=True, exist_ok=True)

    # Rewrite pyvenv.cfg with canonical base_bin so the sandbox only needs base_prefix mounted.
    cfg_lines: list[str] = []
    saw_home = False
    for line in pyvenv_cfg.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("home"):
            cfg_lines.append(f"home = {base_bin}")
            saw_home = True
        else:
            cfg_lines.append(line)
    if not saw_home:
        cfg_lines.insert(0, f"home = {base_bin}")
    (venv_ro_dir / "pyvenv.cfg").write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")

    for py_alias in ("python", "python3", py_ver_name):
        link = venv_ro_bin / py_alias
        if link.exists() or link.is_symlink():
            link.unlink()
        os.symlink(resolved_python, link)

    # Inside bwrap, site-packages is mounted at a neutral path inside work_dir.
    site_packages_dst = work_dir / ".site-packages-ro"
    site_packages_dst.mkdir(parents=True, exist_ok=True)
    link_target_root = site_packages_src if in_verified_sandbox() else site_packages_dst

    for entry in sorted(site_packages_src.iterdir()):
        if _is_editable_or_external_site_entry(entry, venv_resolved):
            continue
        os.symlink(link_target_root / entry.name, venv_ro_site / entry.name)

    extra_bins: list[tuple[Path, Path]] = []
    for tool_name in ("ty", "ruff"):
        src_bin = venv_resolved / "bin" / tool_name
        if src_bin.is_file():
            dst_bin = venv_ro_bin / tool_name
            if in_verified_sandbox():
                os.symlink(src_bin.resolve(strict=True), dst_bin)
            else:
                dst_bin.touch()
                extra_bins.append((src_bin.resolve(strict=True), dst_bin))

    base_mount = None if _is_under_base_os(base_prefix) else base_prefix
    return venv_ro_dir, site_packages_src, site_packages_dst, base_mount, extra_bins


def _populate_allowlisted_web_node_modules(
    selected_modules: Path,
    dep_mount_dst: Path,
    target_modules_dir: Path,
    allowlist: set[str],
) -> None:
    """Create writable ``web/node_modules`` linking ONLY allowlisted third-party entries."""
    if target_modules_dir.is_symlink():
        target_modules_dir.unlink()
    elif target_modules_dir.exists():
        shutil.rmtree(target_modules_dir)
    target_modules_dir.mkdir(parents=True, exist_ok=True)

    link_base = selected_modules if in_verified_sandbox() else dep_mount_dst
    for rel_entry in sorted(allowlist):
        if rel_entry in {".vite", ".vite-temp"}:
            continue
        src = selected_modules / rel_entry
        if not src.exists():
            continue
        dst = target_modules_dir / rel_entry
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            continue
        os.symlink(link_base / rel_entry, dst)


def _verify_web_node_modules(lock_path: Path, modules_dir: Path) -> list[str]:
    """Verify ``modules_dir`` matches every non-optional non-link hash in ``lock_path``."""
    installed_lock = modules_dir / ".package-lock.json"
    if not modules_dir.is_dir() or not installed_lock.is_file():
        return [f"missing installed web packages at {modules_dir}"]
    try:
        want = json.loads(lock_path.read_text(encoding="utf-8")).get("packages", {})
        have = json.loads(installed_lock.read_text(encoding="utf-8")).get("packages", {})
    except (OSError, json.JSONDecodeError) as exc:
        return [f"unreadable web package-lock metadata: {exc}"]

    drift: list[str] = []
    for pkg_key, pkg_meta in want.items():
        if (
            not pkg_key
            or not isinstance(pkg_meta, dict)
            or pkg_meta.get("optional")
            or pkg_meta.get("link") is True
        ):
            continue
        expected_integrity = pkg_meta.get("integrity")
        actual_meta = have.get(pkg_key)
        if not isinstance(actual_meta, dict) or actual_meta.get("integrity") != expected_integrity:
            drift.append(pkg_key)
            continue
        rel_pkg = pkg_key.removeprefix("node_modules/")
        if not (modules_dir / rel_pkg).exists():
            drift.append(pkg_key)
    return drift


def _locate_venv(repo: Path, explicit_venv: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit_venv is not None:
        candidates.append(explicit_venv.resolve())
    else:
        candidates.append((repo / ".venv").resolve())
        for wt in git_worktrees(repo):
            cand = (wt / ".venv").resolve()
            if cand not in candidates:
                candidates.append(cand)
    for cand in candidates:
        if (cand / "bin" / "python").is_file():
            return cand
    return None


def _locate_web_node_modules(repo: Path, explicit_modules: Path | None) -> Path | None:
    candidates: list[Path] = []
    if explicit_modules is not None:
        candidates.append(explicit_modules.resolve())
    else:
        candidates.append((repo / "web" / "node_modules").resolve())
        for wt in git_worktrees(repo):
            cand = (wt / "web" / "node_modules").resolve()
            if cand not in candidates:
                candidates.append(cand)
    for cand in candidates:
        if (cand / ".package-lock.json").is_file():
            return cand
    return None


def _verify_python_venv_offline(
    tree_dir: Path,
    venv_dir: Path,
    curated: CuratedTools,
    ephemeral_home: Path,
    tmp_dir: Path,
) -> None:
    uv_bin = curated.resolved.get("uv")
    if uv_bin is None:
        raise HostPrereqError("missing required host tool 'uv' for offline lock verification")
    host_home = _real_host_home()
    env = sanitized_gate_env(
        curated.dest_dir,
        ephemeral_home,
        tmp_dir,
        extra={
            "UV_PROJECT_ENVIRONMENT": str(venv_dir),
            "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(host_home / ".cache" / "uv")),
            "UV_PYTHON_INSTALL_DIR": os.environ.get(
                "UV_PYTHON_INSTALL_DIR", str(host_home / ".local" / "share" / "uv" / "python")
            ),
            "UV_OFFLINE": "1",
        },
    )
    proc = subprocess.run(
        [
            str(uv_bin),
            "sync",
            "--frozen",
            "--check",
            "--offline",
            "--no-install-project",
            "--inexact",
        ],
        cwd=str(tree_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=60.0,
        check=False,
        close_fds=True,
    )
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout).strip().splitlines()[-8:])
        raise HostPrereqError(
            f"installed Python environment at {venv_dir} differs from committed uv.lock "
            f"(run `uv sync`):\n{tail}"
        )


def _compute_tools_digest(tree_dir: Path) -> str:
    hasher = hashlib.sha256()
    candidates: list[Path] = []
    for sub in ("tools", "web/tools"):
        base = tree_dir / sub
        if base.is_dir():
            candidates.extend(sorted(p for p in base.rglob("*") if p.is_file()))
    for root_file in ("pyproject.toml", "uv.lock", "web/package-lock.json"):
        candidate = tree_dir / root_file
        if candidate.is_file():
            candidates.append(candidate)
    for path in sorted(set(candidates)):
        rel = path.relative_to(tree_dir).as_posix()
        mode = path.stat().st_mode & 0o777
        hasher.update(f"{rel}|{mode:o}|{sha256_file(path)}\n".encode())
    return hasher.hexdigest()


def _snapshot_committed_files(tree_dir: Path) -> list[str]:
    files: list[str] = []
    for path in sorted(tree_dir.rglob("*")):
        if path.is_file() or path.is_symlink():
            files.append(path.relative_to(tree_dir).as_posix())
    return files


def _run_sandboxed(
    cmd: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_s: float,
    mounts: SandboxMounts,
    rw_binds: Sequence[Path],
    include_web_mounts: bool = True,
) -> subprocess.CompletedProcess[str]:
    """Execute ``cmd`` offline inside selective read-only ``bwrap`` (no ``/home`` mount)."""
    run_env = dict(env)
    if in_verified_sandbox():
        actual_cmd = list(cmd)
    else:
        actual_cmd = list(_bwrap_os_base_args(mounts.bwrap_bin))

        for src, dst in mounts.curated_ro_mounts:
            actual_cmd.extend(["--ro-bind", str(src), str(dst)])

        if mounts.venv_base_prefix is not None:
            actual_cmd.extend(
                ["--ro-bind", str(mounts.venv_base_prefix), str(mounts.venv_base_prefix)]
            )

        # Writable per-invocation directories (only what this unit is permitted to touch).
        seen_rw: set[Path] = set()
        for rw_path in rw_binds:
            resolved_rw = rw_path.resolve()
            if resolved_rw in seen_rw:
                continue
            seen_rw.add(resolved_rw)
            actual_cmd.extend(["--bind", str(resolved_rw), str(resolved_rw)])

        # Read-only curated tool PATH and sanitized runtime mounts.
        actual_cmd.extend(["--ro-bind", str(mounts.curated_dir), str(mounts.curated_dir)])
        if mounts.venv_ro_dir is not None:
            actual_cmd.extend(["--ro-bind", str(mounts.venv_ro_dir), str(mounts.venv_ro_dir)])
        if mounts.venv_site_packages_src is not None and mounts.venv_site_packages_dst is not None:
            actual_cmd.extend(
                [
                    "--ro-bind",
                    str(mounts.venv_site_packages_src),
                    str(mounts.venv_site_packages_dst),
                ]
            )
        for src_bin, dst_bin in mounts.venv_extra_bins:
            actual_cmd.extend(["--ro-bind", str(src_bin), str(dst_bin)])

        if include_web_mounts:
            if mounts.dep_modules_src is not None and mounts.dep_modules_dst is not None:
                actual_cmd.extend(
                    ["--ro-bind", str(mounts.dep_modules_src), str(mounts.dep_modules_dst)]
                )
            if mounts.playwright_src is not None and mounts.playwright_dst is not None:
                actual_cmd.extend(
                    ["--ro-bind", str(mounts.playwright_src), str(mounts.playwright_dst)]
                )

        actual_cmd.extend(
            [
                "--remount-ro",
                "/",
                "--unshare-net",
                "--die-with-parent",
                "--chdir",
                str(cwd),
                "--",
                *cmd,
            ]
        )

    return subprocess.run(
        actual_cmd,
        cwd=str(cwd),
        env=run_env,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
        close_fds=True,
    )


def _tail_output(proc: subprocess.CompletedProcess[str], lines: int = 25) -> str:
    combined = f"{proc.stdout}\n{proc.stderr}".strip()
    if not combined:
        return f"exit {proc.returncode}"
    return "\n".join(combined.splitlines()[-lines:])


def _discover_python_tests(tree_dir: Path, *, is_full_repo: bool) -> list[str]:
    if is_full_repo:
        found = sorted(
            p.relative_to(tree_dir).as_posix()
            for p in (tree_dir / "src" / "test").glob("test_agentic_ci_*.py")
            if p.is_file()
        )
        for fixed in (
            "src/test/test_home_products.py",
            "src/test/test_map_assets.py",
            "src/test/test_ci_quality_gates.py",
            "src/test/test_project_shape.py",
            "src/test/test_openspec_traceability.py",
        ):
            if (tree_dir / fixed).is_file():
                found.append(fixed)
        return sorted(set(found))

    found_synth: list[str] = []
    for root_name in ("src/test", "tests"):
        root = tree_dir / root_name
        if root.is_dir():
            for path in sorted(root.rglob("test_*.py")):
                if path.is_file():
                    found_synth.append(path.relative_to(tree_dir).as_posix())
    return sorted(set(found_synth))


def _python_has_pytest(python_bin: Path) -> bool:
    proc = subprocess.run(
        [str(python_bin), "-c", "import pytest"],
        capture_output=True,
        check=False,
        close_fds=True,
    )
    return proc.returncode == 0


def _slug(rel: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", rel)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hermetic committed-tree gate")
    parser.add_argument("commit", nargs="?", default="HEAD", help="Commit to judge (default: HEAD)")
    parser.add_argument("--no-dep-cache", action="store_true", help="Bypass Layer 2 dep-cache")
    parser.add_argument(
        "--no-reuse",
        action="store_true",
        help="Cold audit: skip all reuse reads while still recording .fail and detecting FLAKY",
    )
    parser.add_argument(
        "--cutover", action="store_true", help="Require all cutover evidence in requirement trace"
    )
    parser.add_argument(
        "--timeout-scale",
        type=float,
        default=1.0,
        help="Finite scale factor in (0, 1.0] applied to per-file hang timeout",
    )
    parser.add_argument(
        "--per-file-timeout",
        type=float,
        default=DEFAULT_PER_FILE_TIMEOUT_S,
        help=f"Finite per-file hang timeout in seconds (max {DEFAULT_PER_FILE_TIMEOUT_S:.0f}s)",
    )
    parser.add_argument(
        "--budget-seconds",
        type=float,
        default=DEFAULT_BUDGET_SECONDS,
        help="Advisory full-gate wall-clock budget in seconds (warns at 80%%, never fails verdict)",
    )
    parser.add_argument(
        "--scope",
        choices=("all", "fast"),
        default="all",
        help="Gate scope (default: all)",
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Repository root (default: resolved from current working directory)",
    )
    parser.add_argument(
        "--venv",
        type=Path,
        default=None,
        help="Explicit Python virtualenv path (still verified offline against uv.lock)",
    )
    parser.add_argument(
        "--web-node-modules",
        type=Path,
        default=None,
        help=(
            "Explicit web/node_modules path "
            "(still verified offline against web/package-lock.json)"
        ),
    )
    return parser.parse_args(argv)


def _fail_early(msg: str, started: float, *, commit: str = "unknown", tree: str = "unknown") -> int:
    print(f"FAIL: {msg}", file=sys.stderr)
    print(
        format_gate_summary(
            status="FAIL",
            commit=commit,
            tree=tree,
            checks=0,
            tests=0,
            failed=1,
            cached=0,
            duration_s=time.monotonic() - started,
        )
    )
    return EXIT_FAIL


def run_gate(args: argparse.Namespace) -> int:
    started = time.monotonic()

    # Validate finite, non-raisable timeout and budget limits.
    if (
        not math.isfinite(args.timeout_scale)
        or args.timeout_scale <= 0
        or args.timeout_scale > 1.0
    ):
        return _fail_early(
            f"--timeout-scale must be finite and in (0, 1.0], got {args.timeout_scale} "
            "(cannot raise timeout above default)",
            started,
        )
    if (
        not math.isfinite(args.per_file_timeout)
        or args.per_file_timeout <= 0
        or args.per_file_timeout > DEFAULT_PER_FILE_TIMEOUT_S
    ):
        return _fail_early(
            f"--per-file-timeout must be finite and in (0, {DEFAULT_PER_FILE_TIMEOUT_S:.1f}], "
            f"got {args.per_file_timeout} (cannot raise timeout above default)",
            started,
        )
    if not math.isfinite(args.budget_seconds) or args.budget_seconds <= 0:
        return _fail_early(
            f"--budget-seconds must be finite and > 0, got {args.budget_seconds}",
            started,
        )

    effective_timeout = min(args.per_file_timeout, DEFAULT_PER_FILE_TIMEOUT_S * args.timeout_scale)

    try:
        start_dir = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
        repo = git_repo_root(start_dir)
        common_dir = git_common_dir(repo)
    except Exception as exc:
        print(f"PREREQ: cannot resolve git repository: {exc}", file=sys.stderr)
        print(
            format_gate_summary(
                status="PREREQ",
                commit="unknown",
                tree="unknown",
                checks=0,
                tests=0,
                failed=1,
                cached=0,
                duration_s=time.monotonic() - started,
            )
        )
        return EXIT_PREREQ

    dirty = git_status_dirty(repo)
    if dirty:
        preview = "\n  ".join(dirty[:20])
        return _fail_early(
            f"refusing to gate dirty or untracked worktree ({len(dirty)} item(s)):\n  {preview}",
            started,
        )

    try:
        sha = git_text(repo, ["rev-parse", "--verify", f"{args.commit}^{{commit}}"])
        tree_sha = git_text(repo, ["rev-parse", "--verify", f"{sha}^{{tree}}"])
    except Exception as exc:
        return _fail_early(f"invalid commit {args.commit!r}: {exc}", started)

    submodules = find_submodules_in_commit(repo, sha)
    if submodules:
        return _fail_early(
            "commit tree contains unsupported submodule(s): " + ", ".join(submodules),
            started,
            commit=sha,
            tree=tree_sha,
        )

    cache_store = CacheStore(common_dir)
    work_dir = Path(tempfile.mkdtemp(prefix="agentic-ci-gate-")).resolve()

    try:
        curated_dir = work_dir / "bin"
        manifest_tmp = work_dir / "host-tools.json"
        try:
            manifest_blob = run_git(repo, ["show", f"{sha}:tools/host-tools.json"]).stdout
        except subprocess.CalledProcessError as exc:
            raise HostPrereqError(
                f"committed commit {sha[:12]} is missing tools/host-tools.json: {exc}"
            ) from exc
        manifest_tmp.write_bytes(manifest_blob)

        curated = build_curated_tool_path(manifest_tmp, curated_dir)
        bwrap_bin = curated.resolved.get("bwrap")
        if bwrap_bin is None:
            raise HostPrereqError("missing required host tool 'bwrap'")
        _probe_bwrap(bwrap_bin)

        # Resolve host runtime binaries up front so Layer 1 & Layer 3 digests include them.
        has_web_in_commit = (
            run_git(repo, ["cat-file", "-e", f"{sha}:web/package.json"], check=False).returncode
            == 0
        )
        venv_dir = _locate_venv(repo, args.venv)
        playwright_browsers_path: Path | None = None
        if has_web_in_commit:
            playwright_browsers_path = _resolve_playwright_browsers_path()
            if playwright_browsers_path is None or not find_chromium_binaries(
                playwright_browsers_path
            ):
                raise HostPrereqError(
                    "missing local Playwright Chromium browser cache "
                    "(install with `npx playwright install chromium`)"
                )

        effective_host_digest, effective_manifest_digest = compute_runtime_tools_digest(
            curated,
            venv_dir=venv_dir,
            playwright_browsers_path=playwright_browsers_path,
        )
        gate_cache_digest = compute_gate_cache_digest(
            effective_manifest_digest,
            cutover=args.cutover,
            scope=args.scope,
            effective_timeout=effective_timeout,
        )

        # Layer 1: tree-level gate pass check (bypassed under --no-reuse; cross-checks .fail).
        if not args.no_reuse:
            hit = cache_store.has_valid_gate_pass(tree_sha, gate_cache_digest)
            if hit is not None:
                checks_n = int(hit.get("checks", 1))
                tests_n = int(hit.get("tests", 1))
                elapsed = time.monotonic() - started
                print(f"cached gate-pass hit for tree {tree_sha[:12]} ({tests_n} tests)")
                print(
                    format_gate_summary(
                        status="PASS",
                        commit=sha,
                        tree=tree_sha,
                        checks=checks_n,
                        tests=tests_n,
                        failed=0,
                        cached=tests_n,
                        duration_s=elapsed,
                    )
                )
                return EXIT_PASS

        # Export committed tree directly from git objects (immune to export-ignore).
        tree_dir = work_dir / "tree"
        export_committed_tree(repo, sha, tree_dir)
        committed_files = _snapshot_committed_files(tree_dir)
        tools_digest = _compute_tools_digest(tree_dir)

        ephemeral_home = work_dir / "home"
        ephemeral_tmp = work_dir / "tmp"
        for sub in (
            ephemeral_home / ".config",
            ephemeral_home / ".cache",
            ephemeral_home / ".local" / "share",
            ephemeral_tmp,
        ):
            sub.mkdir(parents=True, exist_ok=True)

        is_full_repo = (tree_dir / "src" / "main" / "home_products").is_dir()
        has_uv_lock = (tree_dir / "uv.lock").is_file()
        has_web_app = (tree_dir / "web" / "package.json").is_file()

        if is_full_repo and (not has_uv_lock or not has_web_app):
            raise GateFailureError(
                "incomplete repository tree: expected both uv.lock and web/package.json"
            )

        # Prepare selective bwrap mount specification (never mounting /home).
        mounts = SandboxMounts(
            bwrap_bin=bwrap_bin,
            curated_dir=curated.dest_dir,
            curated_ro_mounts=_curated_tool_ro_mounts(curated),
        )

        # Verify offline locked Python dependencies & prepare sanitized .venv-ro.
        sandbox_python: Path | None = None
        sandbox_ty: Path | None = None
        if has_uv_lock:
            if venv_dir is None:
                raise HostPrereqError(
                    "missing Python virtual environment (.venv); run `uv sync` first"
                )
            _verify_python_venv_offline(tree_dir, venv_dir, curated, ephemeral_home, ephemeral_tmp)
            (
                mounts.venv_ro_dir,
                mounts.venv_site_packages_src,
                mounts.venv_site_packages_dst,
                mounts.venv_base_prefix,
                mounts.venv_extra_bins,
            ) = _prepare_sanitized_venv(venv_dir, work_dir)
            sandbox_python = mounts.venv_ro_dir / "bin" / "python"
            ty_candidate = mounts.venv_ro_dir / "bin" / "ty"
            if ty_candidate.exists() or ty_candidate.is_symlink():
                sandbox_ty = ty_candidate
        else:
            if venv_dir is not None and _python_has_pytest(venv_dir / "bin" / "python"):
                (
                    mounts.venv_ro_dir,
                    mounts.venv_site_packages_src,
                    mounts.venv_site_packages_dst,
                    mounts.venv_base_prefix,
                    mounts.venv_extra_bins,
                ) = _prepare_sanitized_venv(venv_dir, work_dir)
                sandbox_python = mounts.venv_ro_dir / "bin" / "python"
            elif _python_has_pytest(Path(sys.executable)):
                sandbox_python = Path(sys.executable)
            elif curated.resolved.get("python3") and _python_has_pytest(
                curated.resolved["python3"]
            ):
                sandbox_python = curated.resolved["python3"]

        if playwright_browsers_path is not None:
            pw_dst = work_dir / ".pw-ro"
            pw_dst.mkdir(parents=True, exist_ok=True)
            mounts.playwright_src = playwright_browsers_path
            mounts.playwright_dst = pw_dst

        with contextlib.ExitStack() as dep_stack:
            if has_web_app:
                web_lock = tree_dir / "web" / "package-lock.json"
                if not web_lock.is_file():
                    raise GateFailureError("web/package.json exists without web/package-lock.json")
                allowlist = web_dep_allowlist(web_lock)
                dep_key = CacheStore.compute_dep_cache_key(
                    {"web/package-lock.json": web_lock.read_bytes()},
                    curated.manifest_bytes,
                    effective_host_digest,
                )
                selected_modules: Path | None = None
                needs_heal = False
                if not args.no_dep_cache and not args.no_reuse:
                    # Acquire LOCK_SH; if integrity verification fails, release LOCK_SH first!
                    candidate_cm = cache_store.acquire_dep_cache_read(dep_key)
                    candidate_modules = candidate_cm.__enter__()
                    if candidate_modules is not None:
                        if _verify_web_node_modules(web_lock, candidate_modules):
                            candidate_cm.__exit__(None, None, None)
                            needs_heal = True
                        else:
                            dep_stack.callback(candidate_cm.__exit__, None, None, None)
                            selected_modules = candidate_modules
                    else:
                        candidate_cm.__exit__(None, None, None)

                if needs_heal:
                    cache_store.invalidate_dep_cache_entry(dep_key)

                if selected_modules is None:
                    local_modules = _locate_web_node_modules(repo, args.web_node_modules)
                    if local_modules is None:
                        raise HostPrereqError(
                            "missing web/node_modules; run `npm ci` inside web/"
                        )
                    drift = _verify_web_node_modules(web_lock, local_modules)
                    if drift:
                        raise HostPrereqError(
                            "installed web packages differ from committed web/package-lock.json: "
                            + ", ".join(drift[:5])
                        )
                    selected_modules = local_modules
                    if not args.no_dep_cache and not args.no_reuse:
                        cache_store.publish_dep_cache(
                            dep_key,
                            local_modules,
                            allowlist,
                            checksum_files=(".package-lock.json",),
                        )

                dep_dst = work_dir / ".dep-ro" / "node_modules"
                dep_dst.mkdir(parents=True, exist_ok=True)
                mounts.dep_modules_src = selected_modules
                mounts.dep_modules_dst = dep_dst
                _populate_allowlisted_web_node_modules(
                    selected_modules, dep_dst, tree_dir / "web" / "node_modules", allowlist
                )

            # All host prerequisites verified! Proceed to Phases 1-3.
            base_extra: dict[str, str] = {"SOURCE_COMMIT": sha[:7]}
            if (tree_dir / "src").is_dir():
                base_extra["PYTHONPATH"] = str(tree_dir / "src")
            if mounts.playwright_dst is not None:
                pw_env_path = (
                    mounts.playwright_src
                    if in_verified_sandbox() and mounts.playwright_src is not None
                    else mounts.playwright_dst
                )
                base_extra["PLAYWRIGHT_BROWSERS_PATH"] = str(pw_env_path)

            gate_env = sanitized_gate_env(
                curated.dest_dir, ephemeral_home, ephemeral_tmp, extra=base_extra
            )
            whole_tree_rw = [tree_dir, ephemeral_home, ephemeral_tmp]

            cpus = max(1, os.cpu_count() or 1)
            phase_workers = max(2, min(4, cpus // 2 or 1))
            checks_count = 0
            failures: list[str] = []

            # --- Phase 1: Parallel lint, typecheck, and builds ---
            phase1_tasks: list[tuple[str, Path, list[str]]] = []
            py_test_files = _discover_python_tests(tree_dir, is_full_repo=is_full_repo)
            node_bin = curated.resolved.get("node")

            if is_full_repo:
                assert sandbox_python is not None
                assert mounts.venv_ro_dir is not None
                assert node_bin is not None
                py_targets = ["tools", "src/main/home_products", *py_test_files]
                ruff_extra_scripts = [
                    s for s in EXECUTABLE_TOOL_SCRIPTS if (tree_dir / s).is_file()
                ]
                for optional_script in (
                    "scripts/check_project_shape.py",
                    "scripts/check_ci_quality_gates.py",
                ):
                    if (tree_dir / optional_script).is_file():
                        py_targets.append(optional_script)

                if sandbox_ty is None:
                    raise HostPrereqError(
                        "missing `ty` binary in virtual environment; run `uv sync`"
                    )

                phase1_tasks.extend(
                    [
                        (
                            "python ruff",
                            tree_dir,
                            [
                                str(sandbox_python),
                                "-m",
                                "ruff",
                                "check",
                                *py_targets,
                                *ruff_extra_scripts,
                            ],
                        ),
                        (
                            "python ty",
                            tree_dir,
                            [
                                str(sandbox_ty),
                                "check",
                                "--python",
                                str(mounts.venv_ro_dir),
                                *py_targets,
                            ],
                        ),
                        (
                            "synthetic city",
                            tree_dir,
                            [
                                str(sandbox_python),
                                "-m",
                                "main.home_products",
                                "--source",
                                "web/fixtures/city",
                                "--buildings",
                                "web/fixtures/city/buildings.geojson",
                                "--out",
                                str(tree_dir / "web" / ".out" / "city"),
                                "--as-of",
                                "2026-07-21",
                            ],
                        ),
                        (
                            "web tsc",
                            tree_dir / "web",
                            [str(node_bin), "node_modules/typescript/bin/tsc", "-b"],
                        ),
                        (
                            "web eslint",
                            tree_dir / "web",
                            [
                                str(node_bin),
                                "node_modules/eslint/bin/eslint.js",
                                ".",
                                "--max-warnings",
                                "0",
                            ],
                        ),
                        (
                            "web vite build",
                            tree_dir / "web",
                            [str(node_bin), "node_modules/vite/bin/vite.js", "build"],
                        ),
                    ]
                )
            else:
                py_compile_targets = [
                    p.relative_to(tree_dir).as_posix()
                    for p in sorted(tree_dir.rglob("*.py"))
                    if p.is_file()
                ]
                if py_compile_targets:
                    syntax_script = (
                        "import ast, pathlib, sys; "
                        "[ast.parse(pathlib.Path(p).read_text(encoding='utf-8'), filename=p) "
                        "for p in sys.argv[1:]]"
                    )
                    phase1_tasks.append(
                        (
                            "python syntax",
                            tree_dir,
                            [
                                str(curated.resolved["python3"]),
                                "-B",
                                "-c",
                                syntax_script,
                                *py_compile_targets,
                            ],
                        )
                    )

            phase1_ok: dict[str, bool] = {}

            def _run_phase1(item: tuple[str, Path, list[str]]) -> tuple[str, bool, str, float]:
                name, cwd, cmd = item
                t0 = time.monotonic()
                try:
                    proc = _run_sandboxed(
                        cmd,
                        cwd=cwd,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    ok = proc.returncode == 0
                    detail = "" if ok else _tail_output(proc)
                except subprocess.TimeoutExpired:
                    ok = False
                    detail = f"timed out after {effective_timeout:.1f}s"
                return name, ok, detail, time.monotonic() - t0

            if phase1_tasks:
                with concurrent.futures.ThreadPoolExecutor(max_workers=phase_workers) as pool:
                    for name, ok, detail, dur in pool.map(_run_phase1, phase1_tasks):
                        checks_count += 1
                        phase1_ok[name] = ok
                        print(f"{'ok  ' if ok else 'FAIL'} {name} ({dur:.2f}s)")
                        if not ok:
                            failures.append(f"{name}: {detail}")

            # --- Phase 2: Parallel offline structural guards ---
            phase2_funcs: list[tuple[str, Any]] = [
                (
                    "hidden tests scan",
                    lambda: scan_hidden_tests(
                        tree_dir,
                        gated_python_tests=py_test_files if is_full_repo else None,
                        is_full_repo=is_full_repo,
                    ),
                ),
                (
                    "module dependency direction",
                    lambda: check_module_dependency_direction(tree_dir),
                ),
                (
                    "agentic-ci trace",
                    lambda: check_agentic_ci_trace(tree_dir),
                ),
            ]

            def _run_doc_integrity() -> list[str]:
                doc_errors, doc_advisories = check_documentation_integrity(tree_dir)
                for adv in doc_advisories:
                    print(f"ADVISORY doc-integrity: {adv}", file=sys.stderr)
                return doc_errors

            phase2_funcs.append(("documentation integrity", _run_doc_integrity))

            if (
                has_web_app
                and node_bin is not None
                and (tree_dir / "web" / "tools" / "budgets.mjs").is_file()
                and phase1_ok.get("synthetic city", False)
                and phase1_ok.get("web vite build", False)
            ):

                def _run_budgets() -> list[str]:
                    proc = _run_sandboxed(
                        [str(node_bin), "tools/budgets.mjs", "dist", ".out/city"],
                        cwd=tree_dir / "web",
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("web size budgets", _run_budgets))

            if (
                has_web_app
                and node_bin is not None
                and (tree_dir / "web" / "tools" / "trace.mjs").is_file()
                and (tree_dir / "web" / "requirements.json").is_file()
            ):

                def _run_web_trace() -> list[str]:
                    cutover_js = "true" if args.cutover else "false"
                    script = (
                        "import('./tools/trace.mjs').then(({trace})=>{"
                        f"const r=trace('..',{{cutover:{cutover_js}}});"
                        "for(const p of r.problems)console.log(p);"
                        "process.exit(r.problems.length?1:0)})"
                    )
                    proc = _run_sandboxed(
                        [str(node_bin), "-e", script],
                        cwd=tree_dir / "web",
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("web requirements trace", _run_web_trace))

            if (tree_dir / "scripts" / "check_project_shape.py").is_file():

                def _run_project_shape() -> list[str]:
                    proc = _run_sandboxed(
                        [str(curated.resolved["python3"]), "scripts/check_project_shape.py", "."],
                        cwd=tree_dir,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("project shape", _run_project_shape))

            if (
                (tree_dir / "scripts" / "check_ci_quality_gates.py").is_file()
                and (tree_dir / ".github" / "workflows" / "ci.yml").is_file()
                and sandbox_python is not None
            ):

                def _run_ci_adapter_check() -> list[str]:
                    assert sandbox_python is not None
                    proc = _run_sandboxed(
                        [str(sandbox_python), "scripts/check_ci_quality_gates.py"],
                        cwd=tree_dir,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("ci quality-gate adapter", _run_ci_adapter_check))

            if (tree_dir / "scripts" / "spec_trace_check.py").is_file() and (
                tree_dir / "openspec"
            ).is_dir():

                def _run_spec_trace() -> list[str]:
                    proc = _run_sandboxed(
                        [
                            str(curated.resolved["python3"]),
                            "scripts/spec_trace_check.py",
                            ".",
                            "--strict",
                        ],
                        cwd=tree_dir,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("openspec strict trace", _run_spec_trace))

            # Slice 5 hooks: semantic compatibility baseline replay & local staging replay.
            if (tree_dir / "compatibility").is_dir():

                def _run_compat_hook() -> list[str]:
                    script = tree_dir / "tools" / "check_compat.py"
                    if not script.is_file():
                        return ["compatibility/ directory present without tools/check_compat.py"]
                    py_exe = str(sandbox_python or curated.resolved["python3"])
                    proc = _run_sandboxed(
                        [py_exe, "tools/check_compat.py"],
                        cwd=tree_dir,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("compatibility replay", _run_compat_hook))

            if (tree_dir / "staging" / "smoke.scenario.json").is_file():

                def _run_staging_hook() -> list[str]:
                    stage_tool = tree_dir / "tools" / "stage"
                    if not stage_tool.is_file():
                        return ["staging/smoke.scenario.json present without tools/stage"]
                    py_exe = str(sandbox_python or curated.resolved["python3"])
                    stage_cmd = [
                        py_exe,
                        "tools/stage",
                        "--replay",
                        "--repo",
                        str(tree_dir),
                    ]
                    if (tree_dir / "web" / "dist" / "index.html").is_file():
                        stage_cmd.extend(["--site-dir", str(tree_dir / "web" / "dist")])
                    stage_cmd.append("staging/smoke.scenario.json")
                    proc = _run_sandboxed(
                        stage_cmd,
                        cwd=tree_dir,
                        env=gate_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=whole_tree_rw,
                    )
                    return [] if proc.returncode == 0 else [_tail_output(proc)]

                phase2_funcs.append(("staging replay", _run_staging_hook))

            def _exec_guard(item: tuple[str, Any]) -> tuple[str, list[str], float]:
                name, fn = item
                t0 = time.monotonic()
                try:
                    problems = fn()
                except Exception as exc:
                    problems = [str(exc)]
                return name, problems, time.monotonic() - t0

            with concurrent.futures.ThreadPoolExecutor(max_workers=phase_workers) as pool:
                for name, problems, dur in pool.map(_exec_guard, phase2_funcs):
                    checks_count += 1
                    ok = not problems
                    print(f"{'ok  ' if ok else 'FAIL'} {name} ({dur:.2f}s)")
                    if not ok:
                        failures.append(f"{name}:\n  " + "\n  ".join(problems[:25]))

            # --- Phase 3: Test suite with Layer 3 test-reuse ---
            total_tests = 0
            cached_tests = 0
            unit_keys_recorded: list[str] = []
            accounted_py_files: set[str] = set()
            expected_web_tests: list[str] = []
            if has_web_app and (tree_dir / "web" / "test").is_dir():
                expected_web_tests = sorted(
                    p.relative_to(tree_dir).as_posix()
                    for p in (tree_dir / "web" / "test").rglob("*.test.ts")
                    if p.is_file()
                )
            journey_files: list[str] = []
            if has_web_app and args.scope == "all" and (tree_dir / "web" / "journeys").is_dir():
                journey_files = sorted(
                    p.relative_to(tree_dir).as_posix()
                    for p in (tree_dir / "web" / "journeys").glob("*.mjs")
                    if p.is_file()
                )

            if not py_test_files and not expected_web_tests and not journey_files:
                failures.append("suite integrity: zero test files discovered")

            if py_test_files and sandbox_python is None:
                raise HostPrereqError(
                    "Python test files discovered but no Python environment "
                    "with pytest is available"
                )

            fixed_logical_env = {
                "LC_ALL": "C.UTF-8",
                "LANG": "C.UTF-8",
                "TZ": "UTC",
                "CI": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1",
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "SCOPE": args.scope,
            }

            junit_dir = work_dir / "junit"
            junit_dir.mkdir(parents=True, exist_ok=True)
            isolated_base = work_dir / "isolated"
            isolated_base.mkdir(parents=True, exist_ok=True)

            def _run_py_test_unit(
                rel_test: str,
            ) -> tuple[str, str | None, int, int, list[str], str | None, str]:
                t0 = time.monotonic()
                try:
                    mode, declared = parse_test_reuse_declaration(tree_dir / rel_test)
                    if mode == "narrowed":
                        input_paths = sorted(
                            set([rel_test, *expand_declared_inputs(tree_dir, declared)])
                        )
                    else:
                        input_paths = committed_files
                except GateFailureError as exc:
                    return (
                        rel_test,
                        None,
                        0,
                        0,
                        [],
                        f"pytest {rel_test}: {exc}",
                        f"FAIL pytest {rel_test}",
                    )

                unit_id = f"pytest:{rel_test}"
                reuse_key = CacheStore.compute_test_reuse_key(
                    tree_dir,
                    input_paths,
                    tools_digest=tools_digest,
                    manifest_digest=effective_manifest_digest,
                    host_tools_digest=effective_host_digest,
                    timeout_s=effective_timeout,
                    fixed_env=fixed_logical_env,
                    unit_id=unit_id,
                )

                cached_ev = cache_store.lookup_test_reuse(reuse_key, allow_reuse=not args.no_reuse)
                if cached_ev is not None:
                    n_tests = int(cached_ev["tests_run"])
                    return (
                        rel_test,
                        reuse_key,
                        n_tests,
                        n_tests,
                        list(cached_ev["test_files"]),
                        None,
                        f"cached pytest {rel_test} ({n_tests} tests)",
                    )

                unit_slug = _slug(rel_test)
                if mode == "narrowed":
                    # Per-unit isolated mounts: never bind tree_dir or shared work_dir!
                    unit_sandbox = isolated_base / unit_slug
                    run_root = unit_sandbox / "view"
                    unit_home = unit_sandbox / "home"
                    unit_tmp = unit_sandbox / "tmp"
                    unit_junit_dir = unit_sandbox / "junit"
                    for d in (
                        unit_home / ".config",
                        unit_home / ".cache",
                        unit_home / ".local" / "share",
                        unit_tmp,
                        unit_junit_dir,
                    ):
                        d.mkdir(parents=True, exist_ok=True)
                    CacheStore.materialize_isolated_view(tree_dir, input_paths, run_root)
                    junit_file = unit_junit_dir / f"{unit_slug}.xml"
                    unit_rw_binds = [run_root, unit_home, unit_tmp, unit_junit_dir]
                    include_web = False
                else:
                    run_root = tree_dir
                    unit_home = ephemeral_home
                    unit_tmp = ephemeral_tmp
                    junit_file = junit_dir / f"{unit_slug}.xml"
                    unit_rw_binds = [*whole_tree_rw, junit_dir]
                    include_web = True

                py_extra: dict[str, str] = {
                    "SOURCE_COMMIT": sha[:7],
                    "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                }
                if (run_root / "src").is_dir():
                    py_extra["PYTHONPATH"] = str(run_root / "src")
                else:
                    py_extra["PYTHONPATH"] = str(run_root)
                if include_web and mounts.playwright_dst is not None:
                    pw_p = (
                        mounts.playwright_src
                        if in_verified_sandbox() and mounts.playwright_src is not None
                        else mounts.playwright_dst
                    )
                    py_extra["PLAYWRIGHT_BROWSERS_PATH"] = str(pw_p)

                py_env = sanitized_gate_env(
                    curated.dest_dir, unit_home, unit_tmp, extra=py_extra
                )

                assert sandbox_python is not None
                cmd = [
                    str(sandbox_python),
                    "-m",
                    "pytest",
                    "-q",
                    "-o",
                    "addopts=",
                    "-p",
                    "no:cacheprovider",
                    f"--junitxml={junit_file}",
                    rel_test,
                ]
                try:
                    proc = _run_sandboxed(
                        cmd,
                        cwd=run_root,
                        env=py_env,
                        timeout_s=effective_timeout,
                        mounts=mounts,
                        rw_binds=unit_rw_binds,
                        include_web_mounts=include_web,
                    )
                except subprocess.TimeoutExpired:
                    summary = f"hung/timed out after {effective_timeout:.1f}s"
                    cache_store.record_test_failure(
                        reuse_key,
                        unit_id=unit_id,
                        summary=summary,
                        tree_sha=tree_sha,
                        is_host_prereq=False,
                    )
                    return (
                        rel_test,
                        reuse_key,
                        0,
                        0,
                        [],
                        f"pytest {rel_test}: {summary}",
                        f"FAIL pytest {rel_test} ({time.monotonic() - t0:.2f}s)",
                    )

                try:
                    evidence = judge_pytest_junit(junit_file, rel_test, proc.returncode)
                except GateFailureError as exc:
                    detail = f"{exc}\n{_tail_output(proc, 15)}"
                    cache_store.record_test_failure(
                        reuse_key,
                        unit_id=unit_id,
                        summary=str(exc),
                        tree_sha=tree_sha,
                        is_host_prereq=False,
                    )
                    return (
                        rel_test,
                        reuse_key,
                        0,
                        0,
                        [],
                        f"pytest {rel_test}: {detail}",
                        f"FAIL pytest {rel_test} ({time.monotonic() - t0:.2f}s)",
                    )

                try:
                    cache_store.record_test_pass_or_flaky(
                        reuse_key,
                        unit_id=unit_id,
                        evidence=evidence,
                        tree_sha=tree_sha,
                    )
                except FlakyDetectedError as exc:
                    return (
                        rel_test,
                        reuse_key,
                        0,
                        0,
                        [],
                        str(exc),
                        f"FLAKY pytest {rel_test} ({time.monotonic() - t0:.2f}s)",
                    )

                n_tests = int(evidence["tests_run"])
                return (
                    rel_test,
                    reuse_key,
                    n_tests,
                    0,
                    list(evidence["test_files"]),
                    None,
                    f"ok   pytest {rel_test} ({n_tests} tests, {time.monotonic() - t0:.2f}s)",
                )

            if py_test_files:
                with concurrent.futures.ThreadPoolExecutor(max_workers=phase_workers) as pool:
                    for _rel, ukey, n_t, n_c, files_ran, err_msg, log_line in pool.map(
                        _run_py_test_unit, py_test_files
                    ):
                        checks_count += 1
                        if ukey is not None:
                            unit_keys_recorded.append(ukey)
                        print(log_line)
                        if err_msg is not None:
                            failures.append(err_msg)
                        else:
                            total_tests += n_t
                            cached_tests += n_c
                            accounted_py_files.update(files_ran)

            missing_py = sorted(set(py_test_files) - accounted_py_files)
            if missing_py and not failures:
                failures.append("unexecuted Python test file(s): " + ", ".join(missing_py))

            # Web Vitest unit tests (reusing Phase 1 synthetic city).
            if (
                has_web_app
                and expected_web_tests
                and node_bin is not None
                and phase1_ok.get("synthetic city", False)
            ):
                checks_count += 1
                t0 = time.monotonic()
                vitest_key = CacheStore.compute_test_reuse_key(
                    tree_dir,
                    committed_files,
                    tools_digest=tools_digest,
                    manifest_digest=effective_manifest_digest,
                    host_tools_digest=effective_host_digest,
                    timeout_s=effective_timeout,
                    fixed_env=fixed_logical_env,
                    unit_id="web:vitest",
                )
                unit_keys_recorded.append(vitest_key)
                cached_ev = cache_store.lookup_test_reuse(vitest_key, allow_reuse=not args.no_reuse)
                if cached_ev is not None:
                    n_tests = int(cached_ev["tests_run"])
                    total_tests += n_tests
                    cached_tests += n_tests
                    print(f"cached web vitest ({n_tests} tests)")
                else:
                    vitest_dir = work_dir / "vitest"
                    vitest_dir.mkdir(parents=True, exist_ok=True)
                    vitest_out = vitest_dir / "vitest.json"
                    try:
                        proc = _run_sandboxed(
                            [
                                str(node_bin),
                                "node_modules/vitest/vitest.mjs",
                                "run",
                                "--retry=0",
                                "--reporter=json",
                                f"--outputFile={vitest_out}",
                            ],
                            cwd=tree_dir / "web",
                            env=gate_env,
                            timeout_s=effective_timeout,
                            mounts=mounts,
                            rw_binds=[*whole_tree_rw, vitest_dir],
                        )
                    except subprocess.TimeoutExpired:
                        summary = f"vitest timed out after {effective_timeout:.1f}s"
                        cache_store.record_test_failure(
                            vitest_key,
                            unit_id="web:vitest",
                            summary=summary,
                            tree_sha=tree_sha,
                            is_host_prereq=False,
                        )
                        failures.append(summary)
                        print(f"FAIL web vitest ({time.monotonic() - t0:.2f}s)")
                    else:
                        try:
                            evidence = judge_vitest_json(
                                vitest_out, expected_web_tests, proc.returncode
                            )
                        except GateFailureError as exc:
                            cache_store.record_test_failure(
                                vitest_key,
                                unit_id="web:vitest",
                                summary=str(exc),
                                tree_sha=tree_sha,
                                is_host_prereq=False,
                            )
                            failures.append(f"{exc}\n{_tail_output(proc, 15)}")
                            print(f"FAIL web vitest ({time.monotonic() - t0:.2f}s)")
                        else:
                            try:
                                cache_store.record_test_pass_or_flaky(
                                    vitest_key,
                                    unit_id="web:vitest",
                                    evidence=evidence,
                                    tree_sha=tree_sha,
                                )
                            except FlakyDetectedError as exc:
                                failures.append(str(exc))
                                print(f"FLAKY web vitest ({time.monotonic() - t0:.2f}s)")
                            else:
                                total_tests += int(evidence["tests_run"])
                                print(
                                    f"ok   web vitest ({evidence['tests_run']} tests, "
                                    f"{time.monotonic() - t0:.2f}s)"
                                )

            # Web Playwright journeys (reusing Phase 1 build + synthetic city).
            if (
                has_web_app
                and journey_files
                and args.scope == "all"
                and node_bin is not None
                and phase1_ok.get("synthetic city", False)
                and phase1_ok.get("web vite build", False)
            ):
                checks_count += 1
                t0 = time.monotonic()
                journeys_key = CacheStore.compute_test_reuse_key(
                    tree_dir,
                    committed_files,
                    tools_digest=tools_digest,
                    manifest_digest=effective_manifest_digest,
                    host_tools_digest=effective_host_digest,
                    timeout_s=effective_timeout,
                    fixed_env=fixed_logical_env,
                    unit_id="web:journeys",
                )
                unit_keys_recorded.append(journeys_key)
                cached_ev = cache_store.lookup_test_reuse(
                    journeys_key, allow_reuse=not args.no_reuse
                )
                if cached_ev is not None:
                    n_tests = int(cached_ev["tests_run"])
                    total_tests += n_tests
                    cached_tests += n_tests
                    print(f"cached web journeys ({n_tests} journeys)")
                else:
                    journeys_out = work_dir / "journeys"
                    journeys_out.mkdir(parents=True, exist_ok=True)
                    journeys_timeout = max(effective_timeout, min(300.0, effective_timeout * 2.0))
                    # Software-WebGL Chromium tabs are multi-threaded; cap concurrent
                    # browser workers at 2 so busy hosts do not starve page boot.
                    journey_jobs = min(2, phase_workers)
                    try:
                        proc = _run_sandboxed(
                            [
                                str(node_bin),
                                "tools/journeys.mjs",
                                "--out",
                                str(journeys_out),
                                "--jobs",
                                str(journey_jobs),
                            ],
                            cwd=tree_dir / "web",
                            env=gate_env,
                            timeout_s=journeys_timeout,
                            mounts=mounts,
                            rw_binds=[*whole_tree_rw, journeys_out],
                        )
                    except subprocess.TimeoutExpired:
                        summary = f"journeys timed out after {journeys_timeout:.1f}s"
                        cache_store.record_test_failure(
                            journeys_key,
                            unit_id="web:journeys",
                            summary=summary,
                            tree_sha=tree_sha,
                            is_host_prereq=False,
                        )
                        failures.append(summary)
                        print(f"FAIL web journeys ({time.monotonic() - t0:.2f}s)")
                    else:
                        try:
                            evidence = judge_journeys_json(
                                journeys_out / "results.json",
                                proc.returncode,
                                expected_journey_files=journey_files,
                                tree_dir=tree_dir,
                            )
                        except GateFailureError as exc:
                            cache_store.record_test_failure(
                                journeys_key,
                                unit_id="web:journeys",
                                summary=str(exc),
                                tree_sha=tree_sha,
                                is_host_prereq=False,
                            )
                            failures.append(f"{exc}\n{_tail_output(proc, 15)}")
                            print(f"FAIL web journeys ({time.monotonic() - t0:.2f}s)")
                        else:
                            try:
                                cache_store.record_test_pass_or_flaky(
                                    journeys_key,
                                    unit_id="web:journeys",
                                    evidence=evidence,
                                    tree_sha=tree_sha,
                                )
                            except FlakyDetectedError as exc:
                                failures.append(str(exc))
                                print(f"FLAKY web journeys ({time.monotonic() - t0:.2f}s)")
                            else:
                                total_tests += int(evidence["tests_run"])
                                print(
                                    f"ok   web journeys ({evidence['tests_run']} journeys, "
                                    f"{time.monotonic() - t0:.2f}s)"
                                )

            if total_tests < 1 and not failures:
                failures.append("suite integrity: zero test cases executed")

            duration_s = time.monotonic() - started
            if failures:
                cache_store.invalidate_tree_pass(tree_sha)
                for msg in failures:
                    print(f"\nFAILURE: {msg}", file=sys.stderr)
                print(
                    format_gate_summary(
                        status="FAIL",
                        commit=sha,
                        tree=tree_sha,
                        checks=checks_count,
                        tests=total_tests,
                        failed=len(failures),
                        cached=cached_tests,
                        duration_s=duration_s,
                    )
                )
                return EXIT_FAIL

            if (
                args.scope == "all"
                and cached_tests < total_tests
                and args.budget_seconds > 0
                and duration_s >= 0.8 * args.budget_seconds
            ):
                print(
                    f"ADVISORY: full gate took {duration_s:.2f}s "
                    f"(>= 80% of {args.budget_seconds:.2f}s budget); "
                    "schedule a test-suite curation round",
                    file=sys.stderr,
                )

            try:
                cache_store.write_gate_pass(
                    tree_sha,
                    gate_cache_digest,
                    {
                        "commit": sha,
                        "tree": tree_sha,
                        "manifest_digest": effective_manifest_digest,
                        "checks": checks_count,
                        "tests": total_tests,
                        "failed": 0,
                        "scope": args.scope,
                        "unit_keys": unit_keys_recorded,
                    },
                )
            except FlakyDetectedError as exc:
                print(f"\nFAILURE: {exc}", file=sys.stderr)
                print(
                    format_gate_summary(
                        status="FAIL",
                        commit=sha,
                        tree=tree_sha,
                        checks=checks_count,
                        tests=total_tests,
                        failed=1,
                        cached=cached_tests,
                        duration_s=duration_s,
                    )
                )
                return EXIT_FAIL

            print(
                format_gate_summary(
                    status="PASS",
                    commit=sha,
                    tree=tree_sha,
                    checks=checks_count,
                    tests=total_tests,
                    failed=0,
                    cached=cached_tests,
                    duration_s=duration_s,
                )
            )
            return EXIT_PASS

    except HostPrereqError as exc:
        print(f"PREREQ: {exc}", file=sys.stderr)
        print(
            format_gate_summary(
                status="PREREQ",
                commit=sha,
                tree=tree_sha,
                checks=0,
                tests=0,
                failed=1,
                cached=0,
                duration_s=time.monotonic() - started,
            )
        )
        return EXIT_PREREQ
    except GateFailureError as exc:
        cache_store.invalidate_tree_pass(tree_sha)
        print(f"FAIL: {exc}", file=sys.stderr)
        print(
            format_gate_summary(
                status="FAIL",
                commit=sha,
                tree=tree_sha,
                checks=0,
                tests=0,
                failed=1,
                cached=0,
                duration_s=time.monotonic() - started,
            )
        )
        return EXIT_FAIL
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_gate(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
