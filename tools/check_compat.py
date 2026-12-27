#!/usr/bin/env python3
"""Read-only semantic compatibility baseline verifier (``tools/check_compat.py``).

Replays committed immutable fixtures under ``compatibility/<version>/`` against
current ``main.home_products`` figure rules, catalog group definitions, and the
``web/src/core/load.ts`` ``VERSIONS`` reader contract. Never regenerates or
mutates baseline files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT_DIR / "src"
for candidate in (str(ROOT_DIR), str(SRC_DIR)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from tools.ci_lib import EXIT_FAIL, EXIT_PASS  # noqa: E402

_VERSIONS_BLOCK_RE = re.compile(
    r"export\s+const\s+VERSIONS\s*:\s*Record<string,\s*number>\s*=\s*\{(?P<body>[^}]*)\}",
    re.DOTALL,
)
_KV_RE = re.compile(r"(?P<key>[a-zA-Z0-9_]+)\s*:\s*(?P<val>\d+)")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_web_versions(load_ts: Path) -> dict[str, int] | None:
    if not load_ts.is_file():
        return None
    text = load_ts.read_text(encoding="utf-8")
    match = _VERSIONS_BLOCK_RE.search(text)
    if not match:
        return None
    parsed: dict[str, int] = {}
    for entry in _KV_RE.finditer(match.group("body")):
        parsed[entry.group("key")] = int(entry.group("val"))
    return parsed


def verify_baseline(repo: Path, baseline_dir: Path) -> tuple[int, list[str]]:
    """Verify one immutable compatibility baseline directory; return ``(checks, problems)``."""
    checks = 0
    problems: list[str] = []
    label = baseline_dir.name

    manifest_path = baseline_dir / "manifest.json"
    checks += 1
    if not manifest_path.is_file():
        return checks, [f"{label}: missing manifest.json"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return checks, [f"{label}: invalid manifest.json ({exc})"]

    if not isinstance(manifest, dict) or manifest.get("schema") != 1:
        problems.append(f"{label}: manifest.json must declare schema == 1")
        return checks, problems

    if manifest.get("immutable") is not True:
        problems.append(f"{label}: manifest.json must declare immutable: true")

    declared_files = manifest.get("files")
    if not isinstance(declared_files, dict) or not declared_files:
        problems.append(f"{label}: manifest.json declares no files")
        return checks, problems

    # 1. File integrity & zero stray/symlink files.
    actual_rel_paths: set[str] = set()
    for path in sorted(baseline_dir.rglob("*")):
        rel = path.relative_to(baseline_dir).as_posix()
        if path.is_symlink():
            problems.append(f"{label}: symlink prohibited in baseline: {rel}")
            continue
        if path.is_file():
            actual_rel_paths.add(rel)

    expected_rel_paths = set(declared_files.keys()) | {"manifest.json"}
    stray = sorted(actual_rel_paths - expected_rel_paths)
    if stray:
        problems.append(f"{label}: unexpected stray baseline file(s): {', '.join(stray)}")

    for rel, meta in sorted(declared_files.items()):
        checks += 1
        target = baseline_dir / rel
        if not target.is_file():
            problems.append(f"{label}: missing baseline file {rel}")
            continue
        raw = target.read_bytes()
        expected_bytes = meta.get("bytes")
        expected_sha = meta.get("sha256")
        if expected_bytes is not None and len(raw) != int(expected_bytes):
            problems.append(
                f"{label}/{rel}: byte size {len(raw)} differs from manifest {expected_bytes}"
            )
        actual_sha = hashlib.sha256(raw).hexdigest()
        if actual_sha != expected_sha:
            problems.append(
                f"{label}/{rel}: sha256 {actual_sha[:12]} differs from "
                f"manifest {str(expected_sha)[:12]}"
            )

    if problems:
        return checks, problems

    # 2. Check product versions against web/src/core/load.ts contract.
    product_versions = manifest.get("product_versions", {})
    load_ts_path = repo / "web" / "src" / "core" / "load.ts"
    if load_ts_path.is_file():
        checks += 1
        web_versions = _parse_web_versions(load_ts_path)
        if web_versions is None:
            problems.append(f"{label}: could not parse VERSIONS from web/src/core/load.ts")
        else:
            for prod_name, expected_ver in sorted(product_versions.items()):
                actual_ver = web_versions.get(prod_name)
                if actual_ver != expected_ver:
                    problems.append(
                        f"{label}: product {prod_name} baseline v{expected_ver} "
                        f"!= web/src/core/load.ts v{actual_ver}"
                    )

    # 3. Semantic replay against current main.home_products rules & catalog contract.
    index_data: dict[str, Any] = json.loads(
        (baseline_dir / "index.json").read_text(encoding="utf-8")
    )
    catalog_data: dict[str, Any] = json.loads(
        (baseline_dir / "catalog.json").read_text(encoding="utf-8")
    )
    shard_data: dict[str, Any] = json.loads(
        (baseline_dir / "shards" / "D01.json").read_text(encoding="utf-8")
    )

    from main.home_products.catalog import GROUPS
    from main.home_products.naming import expand_ids
    from main.home_products.products import figures
    from main.home_products.rules import Tx

    checks += 1
    homes = index_data.get("homes", {})
    end_month = index_data.get("end_month", {})
    col_lengths = {len(v) for k, v in homes.items() if k != "id"}
    if len(col_lengths) != 1 or next(iter(col_lengths)) < 1:
        problems.append(f"{label}/index.json: home columns differ in length or are empty")
    else:
        ids = expand_ids(homes["name"], homes["id"])
        if ids != sorted(set(ids)):
            problems.append(f"{label}/index.json: expanded home IDs are not unique and sorted")
        for key, cols in sorted(shard_data.items()):
            checks += 1
            idx = int(key)
            txs = [
                Tx(m, bool(k), a, z, b, f, t)
                for m, k, a, z, b, f, t in zip(*(cols[c] for c in "mkazbft"), strict=True)
            ]
            computed = figures(
                homes["cls"][idx],
                [t for t in txs if not t.is_rent],
                [t for t in txs if t.is_rent],
                end_month,
            )
            for field_name, computed_val in computed.items():
                recorded_val = homes[field_name][idx]
                if recorded_val != computed_val:
                    problems.append(
                        f"{label}: home[{idx}] ({ids[idx]}) {field_name}={recorded_val!r} "
                        f"drifted from current rules ({computed_val!r})"
                    )

    checks += 1
    current_group_ids = {gid for gid, _ in GROUPS}
    baseline_groups = catalog_data.get("groups", [])
    baseline_group_ids = {g["id"] for g in baseline_groups if isinstance(g, dict) and "id" in g}
    missing_groups = sorted(baseline_group_ids - current_group_ids)
    if missing_groups:
        problems.append(
            f"{label}/catalog.json: baseline group(s) removed from current catalog contract: "
            + ", ".join(missing_groups)
        )
    for ds in catalog_data.get("datasets", []):
        if ds.get("group") not in current_group_ids:
            problems.append(
                f"{label}/catalog.json: dataset {ds.get('id')!r} references unsupported group "
                f"{ds.get('group')!r}"
            )

    return checks, problems


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify immutable compatibility baselines")
    parser.add_argument("--repo", type=Path, default=None, help="Repository root")
    parser.add_argument(
        "--compat-dir",
        type=Path,
        default=None,
        help="Compatibility directory (defaults to <repo>/compatibility)",
    )
    return parser.parse_args(argv)


def run_compat(args: argparse.Namespace) -> int:
    repo = args.repo.resolve() if args.repo is not None else ROOT_DIR
    compat_dir = (
        args.compat_dir.resolve() if args.compat_dir is not None else repo / "compatibility"
    )
    if not compat_dir.is_dir():
        print(f"FAIL: compatibility directory not found: {compat_dir}", file=sys.stderr)
        print("COMPAT_SUMMARY: status=FAIL baselines=0 checks=0 failed=1")
        return EXIT_FAIL

    symlink_entries = sorted(
        p.name for p in compat_dir.iterdir() if not p.name.startswith(".") and p.is_symlink()
    )
    if symlink_entries:
        for sname in symlink_entries:
            print(
                f"FAILURE: symlink prohibited in compatibility directory: {sname}",
                file=sys.stderr,
            )
        print(
            f"COMPAT_SUMMARY: status=FAIL baselines=0 checks=1 failed={len(symlink_entries)}"
        )
        return EXIT_FAIL

    baselines = sorted(
        p
        for p in compat_dir.iterdir()
        if not p.name.startswith(".") and not p.is_symlink() and p.is_dir()
    )
    if not baselines:
        print(f"FAIL: no compatibility baselines found in {compat_dir}", file=sys.stderr)
        print("COMPAT_SUMMARY: status=FAIL baselines=0 checks=0 failed=1")
        return EXIT_FAIL

    total_checks = 0
    all_problems: list[str] = []
    for baseline in baselines:
        checks, problems = verify_baseline(repo, baseline)
        total_checks += checks
        all_problems.extend(problems)

    if all_problems:
        for problem in all_problems:
            print(f"FAILURE: {problem}", file=sys.stderr)
        print(
            f"COMPAT_SUMMARY: status=FAIL baselines={len(baselines)} "
            f"checks={total_checks} failed={len(all_problems)}"
        )
        return EXIT_FAIL

    print(
        f"COMPAT_SUMMARY: status=PASS baselines={len(baselines)} "
        f"checks={total_checks} failed=0"
    )
    return EXIT_PASS


def main(argv: Sequence[str] | None = None) -> int:
    return run_compat(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
