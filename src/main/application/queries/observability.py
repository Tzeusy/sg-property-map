"""Structured diagnostics shared by framework-neutral application queries."""

from __future__ import annotations

import hashlib
import inspect
import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, is_dataclass
from functools import wraps
from time import perf_counter
from typing import Any, Literal, ParamSpec, TypeVar

from pydantic import BaseModel

from main.config.logging import get_logger

AudienceScope = Literal["internal", "private_http", "public_export", "parity_verification"]
TransactionOwner = Literal["caller", "none"]


@dataclass(frozen=True, slots=True)
class ApplicationQueryContext:
    """Non-sensitive caller context used to correlate query diagnostics."""

    audience_scope: AudienceScope


INTERNAL_QUERY_CONTEXT = ApplicationQueryContext(audience_scope="internal")
PRIVATE_HTTP_QUERY_CONTEXT = ApplicationQueryContext(audience_scope="private_http")
PUBLIC_EXPORT_QUERY_CONTEXT = ApplicationQueryContext(audience_scope="public_export")
PARITY_VERIFICATION_QUERY_CONTEXT = ApplicationQueryContext(
    audience_scope="parity_verification"
)

_P = ParamSpec("_P")
_R = TypeVar("_R")


def _filter_fingerprint(value: object | None) -> str:
    if value is None:
        normalized: object = {}
    elif isinstance(value, BaseModel):
        normalized = value.model_dump(mode="json")
    elif is_dataclass(value) and not isinstance(value, type):
        normalized = asdict(value)
    else:
        normalized = value
    encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()[:16]


def observed_application_query(
    query_family: str,
    *,
    transaction_owner: TransactionOwner,
    parameter_name: str | None,
    row_count: Callable[[Any], int],
) -> Callable[[Callable[_P, Awaitable[_R]]], Callable[_P, Awaitable[_R]]]:
    """Emit stable completion and failure diagnostics around one typed query."""

    def decorator(function: Callable[_P, Awaitable[_R]]) -> Callable[_P, Awaitable[_R]]:
        signature = inspect.signature(function)

        @wraps(function)
        async def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            # Acquire the logger at call time so test capture and runtime logging
            # reconfiguration cannot be bypassed by a cached bound logger.
            logger = get_logger(__name__, component="application_query")
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            context = bound.arguments.get("context", INTERNAL_QUERY_CONTEXT)
            assert isinstance(context, ApplicationQueryContext)
            filters = bound.arguments.get(parameter_name) if parameter_name is not None else None
            fingerprint = _filter_fingerprint(filters)
            started_at = perf_counter()
            try:
                result = await function(*args, **kwargs)
            except Exception as exc:
                logger.error(
                    "application_query_failed",
                    query_family=query_family,
                    audience_scope=context.audience_scope,
                    transaction_owner=transaction_owner,
                    filter_fingerprint=fingerprint,
                    row_count=None,
                    duration_ms=round((perf_counter() - started_at) * 1000, 3),
                    failure_class=type(exc).__name__,
                )
                raise
            logger.info(
                "application_query_completed",
                query_family=query_family,
                audience_scope=context.audience_scope,
                transaction_owner=transaction_owner,
                filter_fingerprint=fingerprint,
                row_count=row_count(result),
                duration_ms=round((perf_counter() - started_at) * 1000, 3),
                failure_class=None,
            )
            return result

        return wrapper

    return decorator
