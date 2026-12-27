#!/usr/bin/env python3
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path
from typing import Any

from main.public_export.contract_governance import build_backend_contract_snapshot

BACKEND_SNAPSHOT_PATH = Path("src/main/public_export/static_export_contract_snapshot.json")


def _write_or_check_text(path: Path, expected: str, *, write: bool) -> bool:
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(expected, encoding="utf-8")
        return True

    actual = path.read_text(encoding="utf-8") if path.exists() else ""
    if actual == expected:
        return True

    diff = "".join(
        difflib.unified_diff(
            actual.splitlines(keepends=True),
            expected.splitlines(keepends=True),
            fromfile=str(path),
            tofile=f"{path} (expected)",
        )
    )
    print(diff.strip() or f"{path} is missing or out of date.")
    return False


def _write_or_check_json(path: Path, expected_payload: dict[str, Any], *, write: bool) -> bool:
    expected = json.dumps(expected_payload, indent=2, sort_keys=True) + "\n"
    return _write_or_check_text(path, expected, write=write)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate static export contract governance artifacts "
            "(backend schema snapshot)."
        )
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Write/update generated governance artifacts instead of checking for drift.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()

    snapshot_ok = _write_or_check_json(
        BACKEND_SNAPSHOT_PATH,
        build_backend_contract_snapshot(),
        write=args.write,
    )

    if not snapshot_ok:
        print(
            "Static export contract governance drift detected. "
            "Run: uv run python scripts/check_static_export_contract_governance.py --write"
        )
        return 1

    action = "updated" if args.write else "verified"
    print(f"Static export contract governance artifacts {action}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
