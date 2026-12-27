from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import cast

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from sqlalchemy import Connection, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.orm import noload

# Import all models so they are registered with Base.metadata
import main.models as _models
from main.config.logging import get_logger
from main.models.requirement import Requirement
from main.models.source import Source
from main.models.user import User

_ = _models

logger = get_logger(__name__, component="database")

# Locate the alembic.ini that lives at the project root.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_ALEMBIC_INI = _PROJECT_ROOT / "alembic.ini"
_ALEMBIC_SCRIPT_LOCATION = _PROJECT_ROOT / "src" / "main" / "alembic"


def _normalize_optional_str(value: object) -> str | None:
    """Return stripped string values, otherwise None."""
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    return normalized or None


def _source_identifier_for_config(key: str, cfg: dict[str, object]) -> str:
    """Return a deterministic source identifier for one source config entry."""
    configured = _normalize_optional_str(cfg.get("source_identifier"))
    if configured:
        return configured

    dataset_id = _normalize_optional_str(cfg.get("dataset_id"))
    if dataset_id:
        return f"dataset:{dataset_id}"
    return key


def _license_metadata_for_config(cfg: dict[str, object]) -> tuple[str | None, str | None]:
    """Extract optional source license metadata from one source config entry."""
    raw_license = cfg.get("license")
    if not isinstance(raw_license, dict):
        return (None, None)
    raw = cast(Mapping[str, object], raw_license)
    return (
        _normalize_optional_str(raw.get("name")),
        _normalize_optional_str(raw.get("url")),
    )


def _make_alembic_cfg(connection: Connection) -> AlembicConfig:
    """Build an AlembicConfig wired to an existing *connection*.

    The connection is injected into the ``env.py`` ``configure`` call
    via the ``connection`` attribute so that Alembic reuses the current
    transaction rather than creating a new engine/connection pair (which
    would fail inside an already-running async event loop).
    """
    cfg = AlembicConfig(str(_ALEMBIC_INI))
    cfg.set_main_option("script_location", str(_ALEMBIC_SCRIPT_LOCATION))
    cfg.attributes["connection"] = connection
    return cfg


def _run_alembic_upgrade(connection: Connection) -> None:
    """Run ``alembic upgrade head`` using an existing synchronous *connection*.

    This is designed to be called via ``conn.run_sync(...)`` from an async
    engine, avoiding the ``asyncio.run()`` re-entrance problem in env.py.
    """
    cfg = _make_alembic_cfg(connection)
    alembic_command.upgrade(cfg, "head")


async def init_db(engine: AsyncEngine) -> None:
    """Initialise the database schema.

    Runs all pending migrations (``alembic upgrade head``) using the provided
    async engine's synchronous connection. This avoids re-entrance issues
    with ``asyncio.run()`` when called from an existing event loop
    (e.g. FastAPI lifespan, pytest-asyncio fixtures).

    Args:
        engine: The async SQLAlchemy engine to use.
    """
    try:
        async with engine.begin() as conn:
            await conn.run_sync(_run_alembic_upgrade)
    except Exception:
        logger.exception("alembic_upgrade_failed")
        raise
    logger.info("alembic_upgrade_complete")


async def seed_sources(session: AsyncSession) -> None:
    """Ensure ``sources`` table is populated from ``config/sources.yaml``.

    For each source defined in the YAML config, insert a row if no row
    with that name exists yet. Existing rows preserve runtime state like
    ``last_run_at`` while config-backed metadata is kept in sync.
    """
    from main.config.settings import get_settings

    settings = get_settings()
    sources_cfg = settings.sources_config
    if not sources_cfg:
        return

    # Avoid triggering relationship preloads during startup seeding; those can
    # fan out into unrelated tables and fail early under partial schema drift.
    existing_sources = {
        src.name: src
        for src in (
            await session.execute(
                select(Source).options(
                    noload(Source.runs),
                    noload(Source.listings),
                )
            )
        ).scalars().all()
    }

    added = 0
    updated = 0
    for key, cfg in sources_cfg.items():
        if not isinstance(cfg, dict):
            continue

        name = cfg.get("name", key)
        source_identifier = _source_identifier_for_config(key, cfg)
        dataset_id = _normalize_optional_str(cfg.get("dataset_id"))
        dataset_family = _normalize_optional_str(cfg.get("dataset_family"))
        extraction_method = _normalize_optional_str(cfg.get("extraction_method"))
        refresh_cadence = _normalize_optional_str(cfg.get("refresh_cadence"))
        license_name, license_url = _license_metadata_for_config(cfg)

        if name in existing_sources:
            # Update mutable config fields if they changed.
            src = existing_sources[name]
            changed = False

            new_strategy = cfg.get("collection_strategy")
            if isinstance(new_strategy, str) and src.collection_strategy != new_strategy:
                src.collection_strategy = new_strategy
                changed = True

            if src.source_identifier != source_identifier:
                src.source_identifier = source_identifier
                changed = True
            if src.dataset_id != dataset_id:
                src.dataset_id = dataset_id
                changed = True
            if src.dataset_family != dataset_family:
                src.dataset_family = dataset_family
                changed = True
            if src.extraction_method != extraction_method:
                src.extraction_method = extraction_method
                changed = True
            if src.refresh_cadence != refresh_cadence:
                src.refresh_cadence = refresh_cadence
                changed = True
            if src.license_name != license_name:
                src.license_name = license_name
                changed = True
            if src.license_url != license_url:
                src.license_url = license_url
                changed = True

            if changed:
                updated += 1
            continue

        collection_strategy = cfg.get("collection_strategy")
        source_type = cfg.get("type")
        if not isinstance(collection_strategy, str) or not isinstance(source_type, str):
            continue

        session.add(Source(
            name=name,
            source_identifier=source_identifier,
            dataset_id=dataset_id,
            dataset_family=dataset_family,
            extraction_method=extraction_method,
            refresh_cadence=refresh_cadence,
            license_name=license_name,
            license_url=license_url,
            type=source_type,
            compliance_mode=cfg.get("compliance_mode"),
            collection_strategy=collection_strategy,
            base_url=cfg.get("base_url"),
            rate_limit_rpm=cfg.get("rate_limit_rpm"),
        ))
        added += 1

    if added or updated:
        await session.flush()
    if added:
        logger.info("sources_seeded", count=added)
    if updated:
        logger.info("sources_strategy_updated", count=updated)


async def seed_default_requirement(session: AsyncSession) -> None:
    """Ensure a default requirement exists for first-run environments.

    Creates a default "system" user and requirement on first run.
    The default requirement intentionally leaves ``target_areas`` unset.
    """

    # --- Ensure a default user exists ---
    default_user_name = "system"
    stmt = select(User).where(User.display_name == default_user_name)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        user = User(display_name=default_user_name)
        session.add(user)
        await session.flush()
        logger.info("default_user_seeded", display_name=user.display_name, user_id=user.id)

    # --- Ensure a default requirement exists ---
    default_label = "Default Requirement"
    stmt = select(Requirement).where(Requirement.label == default_label)
    existing_req = (await session.execute(stmt)).scalar_one_or_none()
    if existing_req is None:
        # Check if there are any existing requirements at all
        count_stmt = select(Requirement.id).limit(1)
        has_any = (await session.execute(count_stmt)).first() is not None
        if not has_any:
            req = Requirement(
                user_id=user.id,
                label=default_label,
                property_type="condo",
                listing_type="rent",
                target_areas=None,
                bedrooms_min=2,
                study_required=False,
                alerts_enabled=True,
            )
            session.add(req)
            await session.flush()
            logger.info(
                "default_requirement_seeded",
                requirement_id=req.id,
                target_area_count=0,
            )
