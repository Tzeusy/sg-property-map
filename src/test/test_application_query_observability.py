"""Behavior tests for application-query diagnostics."""

from __future__ import annotations

from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from structlog.testing import capture_logs

from main.application.queries.errors import ApplicationQueryValidationError
from main.application.queries.geodata import (
    AmenitiesQuery,
    SportsSubtypeCode,
    query_amenities,
)
from main.application.queries.observability import (
    PARITY_VERIFICATION_QUERY_CONTEXT,
    PRIVATE_HTTP_QUERY_CONTEXT,
    PUBLIC_EXPORT_QUERY_CONTEXT,
    ApplicationQueryContext,
    observed_application_query,
)
from main.application.queries.transport_style import query_transport_style_contract


@pytest.mark.parametrize(
    ("context", "audience_scope"),
    [
        (PRIVATE_HTTP_QUERY_CONTEXT, "private_http"),
        (PUBLIC_EXPORT_QUERY_CONTEXT, "public_export"),
        (PARITY_VERIFICATION_QUERY_CONTEXT, "parity_verification"),
    ],
)
async def test_query_completion_emits_required_diagnostics(
    context: ApplicationQueryContext,
    audience_scope: str,
) -> None:
    with capture_logs() as logs:
        result = await query_transport_style_contract(context=context)

    completion = next(log for log in logs if log["event"] == "application_query_completed")
    assert completion["query_family"] == "transport_style"
    assert completion["audience_scope"] == audience_scope
    assert completion["transaction_owner"] == "none"
    assert completion["filter_fingerprint"]
    assert completion["row_count"] == len(result.train_lines)
    assert completion["duration_ms"] >= 0
    assert completion["failure_class"] is None


async def test_query_failure_emits_required_diagnostics() -> None:
    params = AmenitiesQuery(
        sports_subtypes=(SportsSubtypeCode.BADMINTON_COURT,),
    )
    with capture_logs() as logs, pytest.raises(ApplicationQueryValidationError):
        await query_amenities(cast(AsyncSession, object()), params)

    failure = next(log for log in logs if log["event"] == "application_query_failed")
    assert failure["query_family"] == "amenities"
    assert failure["audience_scope"] == "internal"
    assert failure["transaction_owner"] == "caller"
    assert failure["filter_fingerprint"]
    assert failure["row_count"] is None
    assert failure["duration_ms"] >= 0
    assert failure["failure_class"] == "ApplicationQueryValidationError"


async def test_query_failure_never_logs_exception_or_filter_values() -> None:
    raw_filter = "private-project-name"
    raw_exception = "database statement with secret-bound-value"

    @observed_application_query(
        "safety_probe",
        transaction_owner="none",
        parameter_name="params",
        row_count=lambda result: len(result),
    )
    async def failing_query(params: str) -> list[object]:
        del params
        raise RuntimeError(raw_exception)

    with capture_logs() as logs, pytest.raises(RuntimeError, match=raw_exception):
        await failing_query(raw_filter)

    failure = next(log for log in logs if log["event"] == "application_query_failed")
    rendered = repr(failure)
    assert raw_filter not in rendered
    assert raw_exception not in rendered
    assert "exception" not in failure
    assert "exc_info" not in failure
