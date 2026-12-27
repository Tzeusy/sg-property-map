from __future__ import annotations

# ruff: noqa: E402, I001

import argparse
import asyncio
from datetime import date
from pathlib import Path

from main.config.logging import get_logger, setup_logging

setup_logging()

from main.db.init import init_db
from main.db.session import _get_session_factory, get_session
from main.public_export.service import (
    _ALL_DATASET_KEYS,
    default_output_dir,
    export_static_public_artifacts,
    rollback_static_public_artifacts,
)

logger = get_logger(__name__, component="public_export")


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export static public map artifacts from canonical database state.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_output_dir(),
        help="Directory that will receive the exported manifest and dataset files.",
    )
    parser.add_argument(
        "--dataset",
        action="append",
        choices=[*_ALL_DATASET_KEYS, "all"],
        help="Dataset to export. Repeat for multiple datasets. Default is all datasets.",
    )
    parser.add_argument(
        "--as-of",
        type=_parse_date,
        default=None,
        help="Optional as-of date (YYYY-MM-DD) for geodata payloads.",
    )
    parser.add_argument(
        "--retain-revisions",
        type=int,
        default=5,
        help=(
            "Number of historical revisions to retain "
            "(active/rollback revisions are always protected)."
        ),
    )
    parser.add_argument(
        "--rollback",
        action="store_true",
        help="Activate the previous (or selected) revision without generating new artifacts.",
    )
    parser.add_argument(
        "--rollback-revision",
        default=None,
        help="Specific revision ID to activate when --rollback is provided.",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> int:
    if args.rollback:
        result = rollback_static_public_artifacts(
            output_dir=args.output_dir,
            target_revision=args.rollback_revision,
            retention_limit=args.retain_revisions,
        )
        logger.info(
            "static_public_export_rollback_complete",
            output_dir=str(result.output_dir),
            active_revision=result.manifest.get("publication", {}).get("active_revision"),
            previous_revision=result.manifest.get("publication", {}).get("previous_revision"),
        )
        return 0

    factory = _get_session_factory()
    await init_db(factory.kw["bind"])

    result = None
    async for session in get_session():
        result = await export_static_public_artifacts(
            session,
            output_dir=args.output_dir,
            dataset_keys=args.dataset,
            as_of=args.as_of,
            retention_limit=args.retain_revisions,
        )

    if result is None:
        return 1

    logger.info(
        "static_public_export_complete",
        output_dir=str(result.output_dir),
        datasets=sorted(result.manifest["datasets"].keys()),
    )
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(_run(_parse_args())))


if __name__ == "__main__":
    main()
