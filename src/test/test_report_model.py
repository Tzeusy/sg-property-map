"""Tests for the Report ORM model."""

from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from main.models.notification import Notification
from main.models.report import Report
from main.models.requirement import Requirement
from main.models.user import User

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _seed_user(session: AsyncSession) -> User:
    user = User(display_name="Test User")
    session.add(user)
    await session.flush()
    return user


async def _seed_requirement(session: AsyncSession, user_id: int) -> Requirement:
    req = Requirement(
        user_id=user_id,
        label="Test Requirement",
        property_type="rent",
    )
    session.add(req)
    await session.flush()
    return req


# ---------------------------------------------------------------------------
# Report model tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_report_create_minimal(db_session: AsyncSession) -> None:
    """Report can be created with just a requirement_id."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    report = Report(requirement_id=req.id)
    db_session.add(report)
    await db_session.flush()

    assert report.id is not None
    assert report.requirement_id == req.id
    assert report.deal_count == 0
    assert report.summary_text is None
    assert report.top_deals_json is None
    assert report.pipeline_run_id is None


@pytest.mark.asyncio
async def test_report_create_full(db_session: AsyncSession) -> None:
    """Report stores all fields correctly."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    top_deals = [
        {"requirement_listing_id": 1, "score": -15.0, "is_deal": True},
        {"requirement_listing_id": 2, "score": -12.0, "is_deal": True},
    ]

    report = Report(
        requirement_id=req.id,
        summary_text="# Daily Report\n\nTwo deals found.",
        deal_count=2,
        top_deals_json=top_deals,
        pipeline_run_id="01234567-abcd-ef01-2345-6789abcdef01",
    )
    db_session.add(report)
    await db_session.flush()

    assert report.id is not None
    assert report.summary_text == "# Daily Report\n\nTwo deals found."
    assert report.deal_count == 2
    assert report.top_deals_json == top_deals
    assert report.pipeline_run_id == "01234567-abcd-ef01-2345-6789abcdef01"


@pytest.mark.asyncio
async def test_report_timestamps_auto_set(db_session: AsyncSession) -> None:
    """Report TimestampMixin sets created_at and updated_at on flush."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    report = Report(requirement_id=req.id)
    db_session.add(report)
    await db_session.flush()

    assert report.created_at is not None
    assert report.updated_at is not None


@pytest.mark.asyncio
async def test_report_relationship(db_session: AsyncSession) -> None:
    """Report.requirement relationship loads the parent Requirement."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    report = Report(requirement_id=req.id, summary_text="Summary")
    db_session.add(report)
    await db_session.flush()

    await db_session.refresh(report)
    assert report.requirement is not None
    assert report.requirement.id == req.id


# ---------------------------------------------------------------------------
# Notification model tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_notification_create_minimal(db_session: AsyncSession) -> None:
    """Notification can be created with just a channel."""
    notif = Notification(channel="telegram")
    db_session.add(notif)
    await db_session.flush()

    assert notif.id is not None
    assert notif.channel == "telegram"
    assert notif.status == "pending"
    assert notif.requirement_id is None
    assert notif.payload_json is None
    assert notif.error is None
    assert notif.pipeline_run_id is None


@pytest.mark.asyncio
async def test_notification_create_full(db_session: AsyncSession) -> None:
    """Notification stores all fields correctly."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    payload = {"user_id": user.id, "chat_id": "12345", "summary_length": 512}

    notif = Notification(
        requirement_id=req.id,
        channel="telegram",
        payload_json=payload,
        status="sent",
        error=None,
        pipeline_run_id="01234567-abcd-ef01-2345-6789abcdef01",
    )
    db_session.add(notif)
    await db_session.flush()

    assert notif.id is not None
    assert notif.requirement_id == req.id
    assert notif.payload_json == payload
    assert notif.status == "sent"
    assert notif.pipeline_run_id == "01234567-abcd-ef01-2345-6789abcdef01"


@pytest.mark.asyncio
async def test_notification_failed_status(db_session: AsyncSession) -> None:
    """Notification with status='failed' stores error message."""
    notif = Notification(
        channel="telegram",
        status="failed",
        error="Connection refused",
    )
    db_session.add(notif)
    await db_session.flush()

    assert notif.status == "failed"
    assert notif.error == "Connection refused"


@pytest.mark.asyncio
async def test_notification_timestamps_auto_set(db_session: AsyncSession) -> None:
    """Notification TimestampMixin sets created_at and updated_at on flush."""
    notif = Notification(channel="telegram")
    db_session.add(notif)
    await db_session.flush()

    assert notif.created_at is not None
    assert notif.updated_at is not None


@pytest.mark.asyncio
async def test_notification_relationship(db_session: AsyncSession) -> None:
    """Notification.requirement relationship loads the parent Requirement."""
    user = await _seed_user(db_session)
    req = await _seed_requirement(db_session, user.id)

    notif = Notification(
        requirement_id=req.id,
        channel="telegram",
        status="sent",
    )
    db_session.add(notif)
    await db_session.flush()

    await db_session.refresh(notif)
    assert notif.requirement is not None
    assert notif.requirement.id == req.id


@pytest.mark.asyncio
async def test_notification_null_requirement(db_session: AsyncSession) -> None:
    """Notification with null requirement_id is valid (system-level notification)."""
    notif = Notification(
        channel="telegram",
        payload_json={"message": "Pipeline completed"},
        status="sent",
    )
    db_session.add(notif)
    await db_session.flush()

    assert notif.id is not None
    assert notif.requirement_id is None
