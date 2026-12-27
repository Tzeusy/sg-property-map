"""Tests for user landmark ORM model and user auth columns."""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from main.models.user import User
from main.models.user_landmark import UserLandmark


async def _seed_user(session: AsyncSession) -> User:
    user = User(
        display_name="Landmark User",
        password_hash="hashed-password",
    )
    session.add(user)
    await session.flush()
    return user


@pytest.mark.asyncio
async def test_user_landmark_persists_and_relates_to_user(
    db_session: AsyncSession,
) -> None:
    """A user can persist auth columns and relate to landmarks."""
    user = await _seed_user(db_session)

    landmark = UserLandmark(
        user_id=user.id,
        label="Home",
        address="1 Marina Boulevard",
        postal_code="018989",
        latitude=1.2788,
        longitude=103.8545,
    )
    db_session.add(landmark)
    await db_session.flush()

    refreshed = (await db_session.execute(select(User).where(User.id == user.id))).scalar_one()

    assert refreshed.password_hash == "hashed-password"
    assert len(refreshed.landmarks) == 1
    assert refreshed.landmarks[0].label == "Home"


@pytest.mark.asyncio
async def test_user_landmark_label_unique_per_user(db_session: AsyncSession) -> None:
    """`(user_id, label)` enforces uniqueness for landmarks."""
    user = await _seed_user(db_session)

    db_session.add(
        UserLandmark(
            user_id=user.id,
            label="Work",
            address="10 Anson Road",
        )
    )
    await db_session.flush()

    db_session.add(
        UserLandmark(
            user_id=user.id,
            label="Work",
            address="80 Robinson Road",
        )
    )

    with pytest.raises(IntegrityError):
        await db_session.flush()
