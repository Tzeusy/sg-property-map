"""Correlation ID generation and OpenTelemetry context/baggage propagation.

Generates UUIDv7 correlation IDs (time-ordered) and attaches them to the
current OpenTelemetry context as baggage entries.  Also provides helpers for
creating pipeline root spans with standard attributes.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

from opentelemetry import baggage, context, trace
from opentelemetry.context import Context
from uuid_utils import uuid7

if TYPE_CHECKING:
    from collections.abc import Iterator

# Context variable for the current correlation ID (accessible without OTel).
_correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)

# Baggage key used to propagate the correlation ID across service boundaries.
CORRELATION_ID_BAGGAGE_KEY = "correlation_id"

# Name of the tracer used for pipeline spans.
_PIPELINE_TRACER_NAME = "property-agent.pipeline"


def generate_correlation_id() -> str:
    """Generate a new UUIDv7 correlation ID.

    UUIDv7 is time-ordered, making it useful for distributed tracing
    where chronological ordering matters.
    """
    return str(uuid7())


def set_correlation_id(correlation_id: str | None = None) -> Context:
    """Set a correlation ID in the current OTel context and context var.

    If *correlation_id* is ``None``, a fresh UUIDv7 is generated.
    Returns the new OTel context token so callers can restore it later.
    """
    if correlation_id is None:
        correlation_id = generate_correlation_id()

    _correlation_id_var.set(correlation_id)

    ctx = baggage.set_baggage(CORRELATION_ID_BAGGAGE_KEY, correlation_id)
    context.attach(ctx)
    return ctx


def get_correlation_id() -> str | None:
    """Return the current correlation ID, checking baggage first then contextvar."""
    from_baggage = baggage.get_baggage(CORRELATION_ID_BAGGAGE_KEY)
    if from_baggage is not None:
        return str(from_baggage)
    return _correlation_id_var.get()


def clear_correlation_id() -> None:
    """Remove the correlation ID from the context variable.

    Note: OTel baggage is immutable per context; clearing the contextvar
    is sufficient for local cleanup.
    """
    _correlation_id_var.set(None)


# ---------------------------------------------------------------------------
# Pipeline span helpers
# ---------------------------------------------------------------------------


@contextmanager
def pipeline_root_span(
    *,
    trigger_source: str,
    run_id: str | None = None,
    requirement_ids: list[int] | None = None,
    correlation_id: str | None = None,
) -> Iterator[trace.Span]:
    """Create and manage a root span for a full pipeline run.

    Generates a UUIDv7 correlation ID (or uses one provided), sets it as
    the active correlation ID, then starts a span named ``"pipeline.run"``
    carrying standard attributes.

    Parameters
    ----------
    trigger_source:
        How the pipeline was triggered, e.g. ``"scheduled"``, ``"manual"``,
        ``"api"``.
    run_id:
        An optional external run identifier (e.g. a DB run PK).  When
        omitted, the correlation ID is used as the run ID.
    requirement_ids:
        Optional list of requirement IDs being processed.
    correlation_id:
        If supplied, reuse this ID; otherwise a fresh UUIDv7 is generated.

    Yields
    ------
    opentelemetry.trace.Span
        The active root span.  Child spans created within this context
        manager automatically inherit the trace context.
    """
    cid = correlation_id or generate_correlation_id()
    set_correlation_id(cid)

    effective_run_id = run_id or cid

    tracer = trace.get_tracer(_PIPELINE_TRACER_NAME)

    attrs: dict[str, str | int | list[int]] = {
        "pipeline.correlation_id": cid,
        "pipeline.run_id": effective_run_id,
        "pipeline.trigger_source": trigger_source,
    }
    if requirement_ids:
        attrs["pipeline.requirement_ids"] = requirement_ids

    with tracer.start_as_current_span("pipeline.run", attributes=attrs) as span:
        try:
            yield span
        except Exception as exc:
            span.set_status(trace.StatusCode.ERROR, str(exc))
            span.record_exception(exc)
            raise
        finally:
            clear_correlation_id()


@contextmanager
def pipeline_step_span(
    step_name: str,
    *,
    requirement_id: int | None = None,
    extra_attrs: dict[str, str | int] | None = None,
) -> Iterator[trace.Span]:
    """Create a child span for a pipeline step.

    The span inherits the trace context from the active root span (if any).

    Parameters
    ----------
    step_name:
        Name of the pipeline step, e.g. ``"collector"``, ``"curator"``,
        ``"analyst"``, ``"reporter"``, ``"notifier"``.
    requirement_id:
        Requirement ID being processed in this step (if applicable).
    extra_attrs:
        Additional span attributes.
    """
    tracer = trace.get_tracer(_PIPELINE_TRACER_NAME)

    attrs: dict[str, str | int] = {}

    cid = get_correlation_id()
    if cid is not None:
        attrs["pipeline.correlation_id"] = cid

    if requirement_id is not None:
        attrs["pipeline.requirement_id"] = requirement_id

    if extra_attrs:
        attrs.update(extra_attrs)

    with tracer.start_as_current_span(
        f"pipeline.{step_name}", attributes=attrs
    ) as span:
        try:
            yield span
        except Exception as exc:
            span.set_status(trace.StatusCode.ERROR, str(exc))
            span.record_exception(exc)
            raise
