#!/usr/bin/env python3
"""Offline reproducible release packager from committed HEAD (``tools/package``).

Exports committed source via direct git object extraction, verifies offline locked
dependencies when building full artifacts, executes builds inside the zero-``/home``
``bwrap`` sandbox with ``SOURCE_DATE_EPOCH`` pinned to the commit timestamp, emits
``evidence.json``, self-checks for host-path leaks, writes ``release.json``
atomically last, and publishes the completed bundle to ``--out`` (discarding any
incomplete staging directory on error).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import (  # noqa: E402
    EXIT_FAIL,
    EXIT_PASS,
    EXIT_PREREQ,
    GateFailureError,
    HostPrereqError,
    build_curated_tool_path,
    export_committed_tree,
    find_submodules_in_commit,
    git_repo_root,
    git_status_dirty,
    git_text,
    sanitized_gate_env,
    web_dep_allowlist,
)
from tools.gate_cli import (  # noqa: E402
    SandboxMounts,
    _curated_tool_ro_mounts,
    _locate_venv,
    _locate_web_node_modules,
    _populate_allowlisted_web_node_modules,
    _prepare_sanitized_venv,
    _probe_bwrap,
    _run_sandboxed,
    _tail_output,
    _verify_python_venv_offline,
    _verify_web_node_modules,
)
from tools.verify_release_cli import scan_bundle_for_host_paths  # noqa: E402

_REQ_ID_RE = re.compile(r"^ID:\s*(REQ-[A-Za-z0-9_-]+)\s*$", re.MULTILINE)
_TRACKED_INPUT_FILES = (
    "uv.lock",
    "pyproject.toml",
    "web/package.json",
    "web/package-lock.json",
    "tools/host-tools.json",
    "compatibility/v2.0.0/manifest.json",
    "staging/smoke.scenario.json",
    "openspec/specs/agentic-ci/spec.md",
)


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def _copy_regular_tree(src: Path, dst: Path) -> None:
    """Copy a directory tree strictly as regular files (rejecting symlinks)."""
    dst.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(src, followlinks=False):
        root_path = Path(root)
        rel_root = root_path.relative_to(src)
        target_root = dst / rel_root
        target_root.mkdir(parents=True, exist_ok=True)
        for dname in list(dirs):
            if (root_path / dname).is_symlink():
                raise GateFailureError(
                    f"refusing to package symlink directory: {(rel_root / dname).as_posix()}"
                )
        for fname in sorted(files):
            src_file = root_path / fname
            if src_file.is_symlink():
                raise GateFailureError(
                    f"refusing to package symlink file: {(rel_root / fname).as_posix()}"
                )
            shutil.copyfile(src_file, target_root / fname)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    tmp_path = path.parent / f".{path.name}.tmp.{os.getpid()}"
    with tmp_path.open("w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, path)


def _collect_artifact_digests(staging_dir: Path) -> dict[str, dict[str, Any]]:
    artifacts: dict[str, dict[str, Any]] = {}
    for path in sorted(staging_dir.rglob("*")):
        if path.is_symlink():
            raise GateFailureError(
                f"symlink found in staging bundle: {path.relative_to(staging_dir).as_posix()}"
            )
        if not path.is_file():
            continue
        rel = path.relative_to(staging_dir).as_posix()
        if rel == "release.json" or path.name.startswith(".release.json.tmp."):
            continue
        artifacts[rel] = {
            "bytes": path.stat().st_size,
            "sha256": _sha256_file(path),
        }
    return dict(sorted(artifacts.items()))


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Offline reproducible release packager from committed HEAD"
    )
    parser.add_argument("--out", type=Path, required=True, help="Output release directory")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument(
        "--commit", default="HEAD", help="Committed revision to package (default: HEAD)"
    )
    parser.add_argument("--venv", type=Path, default=None, help="Explicit Python virtualenv")
    parser.add_argument(
        "--web-node-modules",
        type=Path,
        default=None,
        help="Explicit web/node_modules directory",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing output directory after staging completes",
    )
    return parser.parse_args(argv)


def run_package(args: argparse.Namespace) -> int:
    out_dir = args.out.resolve()
    if out_dir.exists() and not args.force:
        print(
            f"FAIL: output directory already exists (use --force to replace): {out_dir}",
            file=sys.stderr,
        )
        print("PACKAGE_SUMMARY: status=FAIL commit=unknown tree=unknown artifacts=0")
        return EXIT_FAIL

    try:
        start_dir = args.repo.resolve() if args.repo is not None else Path.cwd().resolve()
        repo = git_repo_root(start_dir)
    except Exception as exc:
        print(f"PREREQ: cannot resolve git repository: {exc}", file=sys.stderr)
        print("PACKAGE_SUMMARY: status=PREREQ commit=unknown tree=unknown artifacts=0")
        return EXIT_PREREQ

    dirty = git_status_dirty(repo)
    if dirty:
        preview = "\n  ".join(dirty[:20])
        print(
            f"FAIL: refusing to package dirty or untracked worktree "
            f"({len(dirty)} item(s)):\n  {preview}",
            file=sys.stderr,
        )
        print("PACKAGE_SUMMARY: status=FAIL commit=unknown tree=unknown artifacts=0")
        return EXIT_FAIL

    try:
        sha = git_text(repo, ["rev-parse", "--verify", f"{args.commit}^{{commit}}"])
        tree_sha = git_text(repo, ["rev-parse", "--verify", f"{sha}^{{tree}}"])
        commit_epoch = int(git_text(repo, ["show", "-s", "--format=%ct", sha]))
    except Exception as exc:
        print(f"FAIL: invalid commit {args.commit!r}: {exc}", file=sys.stderr)
        print("PACKAGE_SUMMARY: status=FAIL commit=unknown tree=unknown artifacts=0")
        return EXIT_FAIL

    submodules = find_submodules_in_commit(repo, sha)
    if submodules:
        print(
            "FAIL: refusing to package commit with submodule(s): " + ", ".join(submodules),
            file=sys.stderr,
        )
        print(f"PACKAGE_SUMMARY: status=FAIL commit={sha} tree={tree_sha} artifacts=0")
        return EXIT_FAIL

    out_dir.parent.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="agentic-ci-pkg-work-")).resolve()
    staging_dir = Path(
        tempfile.mkdtemp(prefix=".agentic-ci-pkg-stage-", dir=str(out_dir.parent))
    ).resolve()
    published = False

    try:
        tree_dir = work_dir / "tree"
        export_committed_tree(repo, sha, tree_dir)

        inputs: dict[str, dict[str, Any]] = {}
        for rel in _TRACKED_INPUT_FILES:
            p = tree_dir / rel
            if p.is_file():
                inputs[rel] = {
                    "bytes": p.stat().st_size,
                    "sha256": _sha256_file(p),
                }

        is_full_repo = (tree_dir / "src" / "main" / "home_products").is_dir() and (
            tree_dir / "web" / "package.json"
        ).is_file()
        compat_verified = False

        if is_full_repo:
            manifest_path = tree_dir / "tools" / "host-tools.json"
            if not manifest_path.is_file():
                raise HostPrereqError(
                    f"committed commit {sha[:12]} is missing tools/host-tools.json"
                )
            curated = build_curated_tool_path(manifest_path, work_dir / "bin")
            bwrap_bin = curated.resolved.get("bwrap")
            if bwrap_bin is None:
                raise HostPrereqError("missing required host tool 'bwrap'")
            _probe_bwrap(bwrap_bin)

            ephemeral_home = work_dir / "home"
            ephemeral_tmp = work_dir / "tmp"
            for sub in (
                ephemeral_home / ".config",
                ephemeral_home / ".cache",
                ephemeral_home / ".local" / "share",
                ephemeral_tmp,
            ):
                sub.mkdir(parents=True, exist_ok=True)

            venv_dir = _locate_venv(repo, args.venv)
            if venv_dir is None:
                raise HostPrereqError("missing Python virtual environment (.venv); run `uv sync`")
            _verify_python_venv_offline(tree_dir, venv_dir, curated, ephemeral_home, ephemeral_tmp)

            mounts = SandboxMounts(
                bwrap_bin=bwrap_bin,
                curated_dir=curated.dest_dir,
                curated_ro_mounts=_curated_tool_ro_mounts(curated),
            )
            (
                mounts.venv_ro_dir,
                mounts.venv_site_packages_src,
                mounts.venv_site_packages_dst,
                mounts.venv_base_prefix,
                mounts.venv_extra_bins,
            ) = _prepare_sanitized_venv(venv_dir, work_dir)
            sandbox_python = mounts.venv_ro_dir / "bin" / "python"

            web_lock = tree_dir / "web" / "package-lock.json"
            if not web_lock.is_file():
                raise GateFailureError("web/package.json exists without web/package-lock.json")
            local_modules = _locate_web_node_modules(repo, args.web_node_modules)
            if local_modules is None:
                raise HostPrereqError("missing web/node_modules; run `npm ci` inside web/")
            drift = _verify_web_node_modules(web_lock, local_modules)
            if drift:
                raise HostPrereqError(
                    "installed web packages differ from committed web/package-lock.json: "
                    + ", ".join(drift[:5])
                )
            allowlist = web_dep_allowlist(web_lock)
            dep_dst = work_dir / ".dep-ro" / "node_modules"
            dep_dst.mkdir(parents=True, exist_ok=True)
            mounts.dep_modules_src = local_modules
            mounts.dep_modules_dst = dep_dst
            _populate_allowlisted_web_node_modules(
                local_modules, dep_dst, tree_dir / "web" / "node_modules", allowlist
            )

            pkg_env = sanitized_gate_env(
                curated.dest_dir,
                ephemeral_home,
                ephemeral_tmp,
                extra={
                    "PYTHONPATH": str(tree_dir / "src"),
                    "SOURCE_COMMIT": sha[:7],
                    "SOURCE_DATE_EPOCH": str(commit_epoch),
                    "TZ": "UTC",
                },
            )
            rw_binds = [tree_dir, ephemeral_home, ephemeral_tmp]

            # Build deterministic synthetic city data.
            city_out = tree_dir / "web" / ".out" / "city"
            city_proc = _run_sandboxed(
                [
                    str(sandbox_python),
                    "-m",
                    "main.home_products",
                    "--source",
                    "web/fixtures/city",
                    "--buildings",
                    "web/fixtures/city/buildings.geojson",
                    "--out",
                    str(city_out),
                    "--as-of",
                    "2026-07-21",
                ],
                cwd=tree_dir,
                env=pkg_env,
                timeout_s=120.0,
                mounts=mounts,
                rw_binds=rw_binds,
            )
            if city_proc.returncode != 0:
                raise GateFailureError(
                    f"synthetic city build failed:\n{_tail_output(city_proc)}"
                )

            # Build production web bundle offline.
            node_bin = curated.resolved.get("node")
            if node_bin is None:
                raise HostPrereqError("missing required host tool 'node'")
            vite_proc = _run_sandboxed(
                [str(node_bin), "node_modules/vite/bin/vite.js", "build"],
                cwd=tree_dir / "web",
                env=pkg_env,
                timeout_s=120.0,
                mounts=mounts,
                rw_binds=rw_binds,
            )
            if vite_proc.returncode != 0:
                raise GateFailureError(f"web vite build failed:\n{_tail_output(vite_proc)}")

            # Verify committed compatibility baselines inside sandbox if present.
            if (tree_dir / "compatibility").is_dir() and (
                tree_dir / "tools" / "check_compat.py"
            ).is_file():
                compat_proc = _run_sandboxed(
                    [str(sandbox_python), "tools/check_compat.py"],
                    cwd=tree_dir,
                    env=pkg_env,
                    timeout_s=60.0,
                    mounts=mounts,
                    rw_binds=rw_binds,
                )
                if compat_proc.returncode != 0:
                    raise GateFailureError(
                        f"compatibility check failed:\n{_tail_output(compat_proc)}"
                    )
                compat_verified = True

            _copy_regular_tree(tree_dir / "web" / "dist", staging_dir / "site")
            _copy_regular_tree(city_out, staging_dir / "site" / "homes")
        else:
            # Minimal deterministic bundle for non-web / synthetic repositories.
            source_manifest: dict[str, dict[str, Any]] = {}
            for path in sorted(tree_dir.rglob("*")):
                if path.is_file() and not path.is_symlink():
                    rel = path.relative_to(tree_dir).as_posix()
                    source_manifest[rel] = {
                        "bytes": path.stat().st_size,
                        "sha256": _sha256_file(path),
                    }
            bundle_dir = staging_dir / "bundle"
            bundle_dir.mkdir(parents=True, exist_ok=True)
            _write_json_atomic(
                bundle_dir / "source-tree-manifest.json",
                {
                    "schema_version": 1,
                    "source_commit": sha,
                    "source_tree": tree_sha,
                    "files": source_manifest,
                },
            )

        if (tree_dir / "compatibility").is_dir():
            _copy_regular_tree(tree_dir / "compatibility", staging_dir / "compatibility")

        spec_path = tree_dir / "openspec" / "specs" / "agentic-ci" / "spec.md"
        capabilities: list[str] = []
        if spec_path.is_file():
            specs_dir = staging_dir / "specs"
            specs_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(spec_path, specs_dir / "agentic-ci.spec.md")
            capabilities = sorted(set(_REQ_ID_RE.findall(spec_path.read_text(encoding="utf-8"))))

        compat_baselines = (
            sorted(
                p.name
                for p in (tree_dir / "compatibility").iterdir()
                if p.is_dir() and not p.name.startswith(".")
            )
            if (tree_dir / "compatibility").is_dir()
            else []
        )

        evidence = {
            "schema_version": 1,
            "source_commit": sha,
            "source_tree": tree_sha,
            "source_date_epoch": commit_epoch,
            "bundle_kind": "property-agent-static-site" if is_full_repo else "source-manifest",
            "capabilities": capabilities,
            "compatibility": {
                "baselines": compat_baselines,
                "verified": compat_verified,
            },
            "staging_scenario": (
                "staging/smoke.scenario.json"
                if (tree_dir / "staging" / "smoke.scenario.json").is_file()
                else None
            ),
            "known_limits": [
                "Static public bundle excludes private API, database, and operator credentials.",
                (
                    "Local packaging defends against accidental drift; verify receipts "
                    "independently via tools/verify-release."
                ),
            ],
        }
        _write_json_atomic(staging_dir / "evidence.json", evidence)

        artifacts = _collect_artifact_digests(staging_dir)

        # Pre-publication host-path leak check.
        leaks = scan_bundle_for_host_paths(staging_dir, sorted(artifacts.keys()))
        if leaks:
            raise GateFailureError(
                "host path leak(s) detected in staged artifacts:\n  " + "\n  ".join(leaks[:10])
            )

        receipt = {
            "schema_version": 1,
            "format": "agentic-ci-release-v1",
            "source": {
                "commit": sha,
                "tree": tree_sha,
                "source_date_epoch": commit_epoch,
            },
            "inputs": dict(sorted(inputs.items())),
            "artifacts": artifacts,
        }
        # Write release.json atomically LAST.
        _write_json_atomic(staging_dir / "release.json", receipt)

        if out_dir.exists():
            shutil.rmtree(out_dir)
        os.replace(staging_dir, out_dir)
        published = True

        print(
            f"PACKAGE_SUMMARY: status=PASS commit={sha} tree={tree_sha} "
            f"artifacts={len(artifacts)}"
        )
        return EXIT_PASS
    except HostPrereqError as exc:
        print(f"PREREQ: {exc}", file=sys.stderr)
        print(f"PACKAGE_SUMMARY: status=PREREQ commit={sha} tree={tree_sha} artifacts=0")
        return EXIT_PREREQ
    except (GateFailureError, OSError, subprocess.SubprocessError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        print(f"PACKAGE_SUMMARY: status=FAIL commit={sha} tree={tree_sha} artifacts=0")
        return EXIT_FAIL
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        if not published and staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)


def main(argv: Sequence[str] | None = None) -> int:
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    return run_package(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
