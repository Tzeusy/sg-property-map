"""CLI entrypoint for geodata baseline ingestion jobs."""

from __future__ import annotations

# ruff: noqa: E402, I001

import argparse
import asyncio
from pathlib import Path

from main.config.logging import get_logger, setup_logging

setup_logging()

from main.db.init import init_db
from main.db.session import _get_session_factory, get_session
from main.geodata.adapters import GEO_DATASET_KEYS
from main.geodata.baseline_ingestion import run_baseline_ingestion
from main.geodata.publication import publish_canonical_geodata

logger = get_logger(__name__, component="geodata")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run baseline geodata ingestion for amenity/transit source snapshots.",
    )
    parser.add_argument(
        "--dataset",
        action="append",
        choices=[*GEO_DATASET_KEYS, "all"],
        help=("Dataset to ingest. Repeat for multiple datasets. Default is all datasets."),
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help=(
            "Optional path to geodata source config YAML (defaults to config/geodata_sources.yaml)."
        ),
    )
    parser.add_argument(
        "--skip-publish",
        action="store_true",
        help=(
            "Only ingest source snapshots; skip canonical publication to amenity/transit tables."
        ),
    )
    parser.add_argument(
        "--accept-smaller",
        action="store_true",
        help="Accept a source that lists under half of the published records.",
    )
    return parser.parse_args()


async def _run(args: argparse.Namespace) -> int:
    factory = _get_session_factory()
    await init_db(factory.kw["bind"])

    summary = None
    publication_summary = None
    async for session in get_session():
        summary = await run_baseline_ingestion(
            session,
            dataset_keys=args.dataset,
            config_path=args.config,
            accept_smaller=args.accept_smaller,
        )
        for result in summary.results:
            logger.info(
                "geodata_baseline_dataset_result",
                dataset_key=result.dataset_key,
                status=result.status,
                source_name=result.source_name,
                snapshot_id=result.snapshot_id,
                record_count=result.record_count,
                message=result.message,
            )
        if args.skip_publish:
            continue

        publication_summary = await publish_canonical_geodata(
            session,
            dataset_keys=args.dataset,
        )
        for result in publication_summary.results:
            logger.info(
                "geodata_publication_dataset_result",
                dataset_key=result.dataset_key,
                status=result.status,
                source_name=result.source_name,
                inserted=result.inserted,
                updated=result.updated,
                closed=result.closed,
                message=result.message,
            )

    if summary is None:
        return 1

    logger.info(
        "geodata_baseline_run_complete",
        published=summary.published,
        skipped=summary.skipped,
        failed=summary.failed,
        datasets=len(summary.results),
    )
    if publication_summary is not None:
        logger.info(
            "geodata_publication_run_complete",
            published=publication_summary.published,
            skipped=publication_summary.skipped,
            failed=publication_summary.failed,
            datasets=len(publication_summary.results),
        )
        if publication_summary.failed:
            return 1
    return 1 if summary.failed else 0


def main() -> None:
    args = _parse_args()
    raise SystemExit(asyncio.run(_run(args)))


if __name__ == "__main__":
    main()
