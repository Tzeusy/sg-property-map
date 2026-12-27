#!/usr/bin/env python3
"""Independent non-executing release receipt verifier (``tools/verify-release``).

Inspects a packaged release directory without executing any packaged code or
mutating any file. Verifies ``release.json`` schema, exact SHA-256 + byte size
of every declared artifact, absence of missing/stray/symlink files, ``evidence.json``
revision agreement, and absence of leaked host workspace paths.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import sys
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tools.ci_lib import EXIT_FAIL, EXIT_PASS  # noqa: E402

_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_INSPECTABLE_SUFFIXES = frozenset(
    {
        ".json",
        ".html",
        ".htm",
        ".js",
        ".mjs",
        ".cjs",
        ".css",
        ".md",
        ".txt",
        ".svg",
        ".map",
        ".yml",
        ".yaml",
        ".toml",
    }
)
_HOST_PATH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("unix-home", re.compile(r"(?<![A-Za-z0-9_])/home/[A-Za-z0-9_.-]+")),
    ("macos-users", re.compile(r"(?<![A-Za-z0-9_])/Users/[A-Za-z0-9_.-]+")),
    ("unix-root-home", re.compile(r"(?<![A-Za-z0-9_])/root/[A-Za-z0-9_.-]+")),
    ("macos-tmp", re.compile(r"(?<![A-Za-z0-9_])/var/folders/[A-Za-z0-9_.-]+")),
    ("ephemeral-ci-tmp", re.compile(r"/tmp/agentic-ci-[A-Za-z0-9_.-]+")),
    ("windows-users", re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}[A-Za-z0-9_.-]+")),
)


def _is_safe_rel_path(rel: str) -> bool:
    if not rel or rel.startswith("/") or "\\" in rel:
        return False
    parts = Path(rel).parts
    return bool(parts) and all(p not in ("", ".", "..") for p in parts)


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def scan_bundle_for_host_paths(bundle_dir: Path, rel_paths: Sequence[str]) -> list[str]:
    """Scan inspectable text and ``.json.gz`` artifacts for leaked host filesystem paths."""
    leaks: list[str] = []
    for rel in rel_paths:
        target = bundle_dir / rel
        rel_lower = rel.lower()
        if rel_lower.endswith(".json.gz"):
            try:
                text = gzip.decompress(target.read_bytes()).decode("utf-8", errors="ignore")
            except (OSError, EOFError, zlib.error) as exc:
                leaks.append(f"{rel}: corrupt or unreadable gzip artifact ({exc})")
                continue
        elif target.suffix.lower() in _INSPECTABLE_SUFFIXES:
            try:
                text = target.read_text(encoding="utf-8", errors="ignore")
            except OSError as exc:
                leaks.append(f"{rel}: unreadable during host-path scan ({exc})")
                continue
        else:
            continue
        for label, pattern in _HOST_PATH_PATTERNS:
            match = pattern.search(text)
            if match is not None:
                leaks.append(f"{rel}: leaked host path ({label}): {match.group(0)!r}")
    return leaks


def verify_release_dir(bundle_dir: Path) -> tuple[str, int, list[str]]:
    """Inspect ``bundle_dir`` without executing anything.

    Returns ``(commit_sha_or_unknown, artifact_count, problems)``.
    """
    problems: list[str] = []
    commit_sha = "unknown"

    if not bundle_dir.exists() or not bundle_dir.is_dir() or bundle_dir.is_symlink():
        return commit_sha, 0, [f"release path is not a regular directory: {bundle_dir}"]

    receipt_path = bundle_dir / "release.json"
    if not receipt_path.exists() or receipt_path.is_symlink() or not receipt_path.is_file():
        return commit_sha, 0, ["missing regular release.json receipt"]

    try:
        receipt: Any = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return commit_sha, 0, [f"invalid release.json: {exc}"]

    if not isinstance(receipt, dict):
        return commit_sha, 0, ["release.json root must be a JSON object"]

    if receipt.get("schema_version") != 1:
        problems.append(
            f"release.json schema_version must be 1, got {receipt.get('schema_version')!r}"
        )
    if receipt.get("format") != "agentic-ci-release-v1":
        problems.append(
            f"release.json format must be 'agentic-ci-release-v1', got {receipt.get('format')!r}"
        )

    source = receipt.get("source")
    if not isinstance(source, dict):
        problems.append("release.json missing 'source' object")
        source_tree = ""
    else:
        raw_commit = source.get("commit", "")
        raw_tree = source.get("tree", "")
        raw_epoch = source.get("source_date_epoch")
        if isinstance(raw_commit, str) and _HEX40_RE.match(raw_commit):
            commit_sha = raw_commit
        else:
            problems.append(f"release.json source.commit is not a 40-char hex SHA: {raw_commit!r}")
        if isinstance(raw_tree, str) and _HEX40_RE.match(raw_tree):
            source_tree = raw_tree
        else:
            source_tree = ""
            problems.append(f"release.json source.tree is not a 40-char hex SHA: {raw_tree!r}")
        if not isinstance(raw_epoch, int) or isinstance(raw_epoch, bool) or raw_epoch < 0:
            problems.append(
                f"release.json source.source_date_epoch must be a non-negative integer: "
                f"{raw_epoch!r}"
            )

    inputs = receipt.get("inputs")
    if not isinstance(inputs, dict):
        problems.append("release.json missing 'inputs' object")
    else:
        for rel, meta in sorted(inputs.items()):
            if not isinstance(rel, str) or not _is_safe_rel_path(rel):
                problems.append(f"release.json unsafe input path: {rel!r}")
            if not isinstance(meta, dict):
                problems.append(f"release.json input {rel!r} metadata must be an object")
                continue
            raw_in_bytes = meta.get("bytes")
            if (
                not isinstance(raw_in_bytes, int)
                or isinstance(raw_in_bytes, bool)
                or raw_in_bytes < 0
            ):
                problems.append(f"release.json input {rel!r} has invalid bytes")
            if not isinstance(meta.get("sha256"), str) or not _HEX64_RE.match(meta["sha256"]):
                problems.append(f"release.json input {rel!r} has invalid sha256")

    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        problems.append("release.json must declare a non-empty 'artifacts' map")
        return commit_sha, 0, problems

    if "evidence.json" not in artifacts:
        problems.append("release.json artifacts missing required 'evidence.json'")
    if "release.json" in artifacts:
        problems.append("release.json must not self-list 'release.json' in artifacts")

    # Walk bundle directory strictly without following symlinks.
    discovered_files: set[str] = set()
    for root, dirs, files in os.walk(bundle_dir, followlinks=False):
        root_path = Path(root)
        for dname in list(dirs):
            dpath = root_path / dname
            if dpath.is_symlink():
                rel = dpath.relative_to(bundle_dir).as_posix()
                problems.append(f"symlink directory prohibited in release bundle: {rel}")
                dirs.remove(dname)
        for fname in files:
            fpath = root_path / fname
            rel = fpath.relative_to(bundle_dir).as_posix()
            if fpath.is_symlink():
                problems.append(f"symlink file prohibited in release bundle: {rel}")
                continue
            if not fpath.is_file():
                problems.append(f"non-regular file prohibited in release bundle: {rel}")
                continue
            discovered_files.add(rel)

    declared_paths: set[str] = set()
    for rel, meta in sorted(artifacts.items()):
        if not isinstance(rel, str) or not _is_safe_rel_path(rel):
            problems.append(f"release.json unsafe artifact path: {rel!r}")
            continue
        declared_paths.add(rel)
        if not isinstance(meta, dict):
            problems.append(f"release.json artifact {rel!r} metadata must be an object")
            continue
        expected_bytes = meta.get("bytes")
        expected_sha = meta.get("sha256")
        if (
            not isinstance(expected_bytes, int)
            or isinstance(expected_bytes, bool)
            or expected_bytes < 0
        ):
            problems.append(f"release.json artifact {rel!r} has invalid bytes")
            continue
        if not isinstance(expected_sha, str) or not _HEX64_RE.match(expected_sha):
            problems.append(f"release.json artifact {rel!r} has invalid sha256")
            continue
        target = bundle_dir / rel
        if rel not in discovered_files or not target.is_file():
            problems.append(f"missing declared artifact: {rel}")
            continue
        actual_bytes = target.stat().st_size
        if actual_bytes != expected_bytes:
            problems.append(
                f"artifact {rel}: byte size {actual_bytes} != receipt {expected_bytes}"
            )
            continue
        actual_sha = _sha256_file(target)
        if actual_sha != expected_sha:
            problems.append(
                f"artifact {rel}: sha256 {actual_sha[:12]} != receipt {expected_sha[:12]}"
            )

    stray_files = sorted(discovered_files - declared_paths - {"release.json"})
    if stray_files:
        problems.append(f"unexpected stray file(s) not in release.json: {', '.join(stray_files)}")

    # Verify evidence.json revision agreement when present.
    evidence_path = bundle_dir / "evidence.json"
    if evidence_path.is_file() and not evidence_path.is_symlink():
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"invalid evidence.json: {exc}")
        else:
            if not isinstance(evidence, dict) or evidence.get("schema_version") != 1:
                problems.append("evidence.json must declare schema_version == 1")
            else:
                if commit_sha != "unknown" and evidence.get("source_commit") != commit_sha:
                    problems.append(
                        f"evidence.json source_commit {evidence.get('source_commit')!r} "
                        f"!= release.json {commit_sha!r}"
                    )
                if source_tree and evidence.get("source_tree") != source_tree:
                    problems.append(
                        f"evidence.json source_tree {evidence.get('source_tree')!r} "
                        f"!= release.json {source_tree!r}"
                    )

    # Scan release.json + all discovered artifacts for leaked host paths.
    inspect_list = sorted(discovered_files)
    problems.extend(scan_bundle_for_host_paths(bundle_dir, inspect_list))

    return commit_sha, len(declared_paths), problems


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Independent non-executing release receipt and bundle verifier"
    )
    parser.add_argument("bundle_dir", type=Path, help="Packaged release directory to verify")
    return parser.parse_args(argv)


def run_verify_release(args: argparse.Namespace) -> int:
    commit_sha, artifact_count, problems = verify_release_dir(args.bundle_dir.resolve())
    if problems:
        for msg in problems:
            print(f"FAILURE: {msg}", file=sys.stderr)
        print(
            f"VERIFY_RELEASE_SUMMARY: status=FAIL commit={commit_sha} "
            f"artifacts={artifact_count} failed={len(problems)}"
        )
        return EXIT_FAIL
    print(
        f"VERIFY_RELEASE_SUMMARY: status=PASS commit={commit_sha} "
        f"artifacts={artifact_count} failed=0"
    )
    return EXIT_PASS


def main(argv: Sequence[str] | None = None) -> int:
    return run_verify_release(parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
