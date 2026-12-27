"""Tests for seed_default_requirement in db/init.py."""

from __future__ import annotations

from sqlalchemy import null, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from main.db.init import seed_default_requirement
from main.models.requirement import Requirement
from main.models.user import User


async def test_seed_creates_default_user_and_requirement(db_session: AsyncSession) -> None:
    """First call creates a system user and a default requirement."""
    await seed_default_requirement(db_session)

    # Verify user was created
    user = (
        await db_session.execute(
            select(User).where(User.display_name == "system")
        )
    ).scalar_one_or_none()
    assert user is not None

    # Verify requirement was created
    reqs = list(
        (await db_session.execute(select(Requirement))).scalars().all()
    )
    assert len(reqs) == 1
    req = reqs[0]
    assert req.user_id == user.id
    assert req.property_type == "condo"
    assert req.target_areas is None
    assert req.label == "Default Requirement"


async def test_seed_is_idempotent(db_session: AsyncSession) -> None:
    """Calling seed_default_requirement twice does not create duplicates."""
    await seed_default_requirement(db_session)
    await seed_default_requirement(db_session)

    reqs = list(
        (await db_session.execute(select(Requirement))).scalars().all()
    )
    assert len(reqs) == 1

    users = list(
        (
            await db_session.execute(
                select(User).where(User.display_name == "system")
            )
        ).scalars().all()
    )
    assert len(users) == 1


async def test_seed_does_not_backfill_null_target_areas(db_session: AsyncSession) -> None:
    """Existing requirements with NULL target_areas remain NULL."""
    # Create a user and requirement with NULL target_areas
    user = User(display_name="test-user")
    db_session.add(user)
    await db_session.flush()

    req = Requirement(
        user_id=user.id,
        label="Some custom requirement",
        property_type="rental",
        target_areas=None,
    )
    db_session.add(req)
    await db_session.flush()
    await db_session.execute(
        update(Requirement)
        .where(Requirement.id == req.id)
        .values(target_areas=null())
    )
    await db_session.flush()
    await db_session.refresh(req)
    assert req.target_areas is None

    # Run seed — should not backfill target_areas
    await seed_default_requirement(db_session)

    await db_session.refresh(req)
    assert req.target_areas is None


async def test_seed_skips_existing_requirements(db_session: AsyncSession) -> None:
    """When requirements already exist, no default requirement is created."""
    # Create a user and a requirement with explicit target_areas
    user = User(display_name="existing-user")
    db_session.add(user)
    await db_session.flush()

    req = Requirement(
        user_id=user.id,
        label="My requirement",
        property_type="sale",
        target_areas=["One Shenton"],
    )
    db_session.add(req)
    await db_session.flush()

    # Run seed — should NOT create a default requirement (one already exists)
    await seed_default_requirement(db_session)

    reqs = list(
        (await db_session.execute(select(Requirement))).scalars().all()
    )
    # Only the manually created one should exist
    assert len(reqs) == 1
    assert reqs[0].label == "My requirement"
    assert reqs[0].target_areas == ["One Shenton"]


async def test_seed_does_not_overwrite_existing_target_areas(
    db_session: AsyncSession,
) -> None:
    """Existing requirements with non-NULL target_areas are left untouched."""
    user = User(display_name="test-user-2")
    db_session.add(user)
    await db_session.flush()

    req = Requirement(
        user_id=user.id,
        label="Specific requirement",
        property_type="rental",
        target_areas=["V on Shenton"],
    )
    db_session.add(req)
    await db_session.flush()

    await seed_default_requirement(db_session)

    await db_session.refresh(req)
    # Should remain unchanged
    assert req.target_areas == ["V on Shenton"]
