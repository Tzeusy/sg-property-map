#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Prepare or remove one run-scoped PostgreSQL database for local quality gates."""

from __future__ import annotations

import argparse
import re

import psycopg
from psycopg import sql

ADMIN_DATABASE_URL = "postgresql://property_agent:property_agent@localhost:54321/postgres"
DATABASE_NAME_PATTERN = re.compile(r"test_property_agent_[0-9a-f]{12}_[0-9a-f]{12}")


def validate_database_name(value: str) -> str:
    """Accept only the immutable namespace owned by the local gate runner."""

    if DATABASE_NAME_PATTERN.fullmatch(value) is None:
        raise argparse.ArgumentTypeError(
            "database name must be test_property_agent_<12 head hex>_<12 run hex>"
        )
    return value


def prepare_database(database_name: str, *, drop_only: bool = False) -> None:
    """Reset or remove the isolated gate database for deterministic evidence."""

    with (
        psycopg.connect(ADMIN_DATABASE_URL, autocommit=True) as connection,
        connection.cursor() as cursor,
    ):
        identifier = sql.Identifier(database_name)
        cursor.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(identifier))
        if not drop_only:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(identifier))


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-name", required=True, type=validate_database_name)
    parser.add_argument("--drop", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    prepare_database(args.database_name, drop_only=args.drop)
    action = "Removed" if args.drop else "Prepared"
    print(f"{action} isolated local-gate database: {args.database_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
