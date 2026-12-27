"""OpenTelemetry instrumentation for httpx clients used by portal collectors.

Provides helper functions to instrument ``httpx.AsyncClient`` instances with
OpenTelemetry spans carrying collector-specific attributes such as the source
portal name, retry attempt number, and listing count.

The instrumentation is opt-in: when telemetry is disabled (no real
TracerProvider installed), all operations are effectively no-ops via the
standard OTel no-op tracer.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from opentelemetry import trace
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.trace import StatusCode

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

# Module-level flag to ensure the global auto-instrumentor runs at most once.
_auto_instrumented: bool = False

# Name of the tracer used for collector httpx spans.
_TRACER_NAME = "property-agent.collectors.httpx"


def auto_instrument_httpx() -> None:
    """Enable global auto-instrumentation for all httpx clients.

    This patches ``httpx.AsyncClient`` and ``httpx.Client`` globally so that
    every HTTP request produces an OpenTelemetry span.  Safe to call multiple
    times; subsequent calls are no-ops.
    """
    global _auto_instrumented
    if _auto_instrumented:
        return
    HTTPXClientInstrumentor().instrument()
    _auto_instrumented = True
    logger.info("httpx auto-instrumentation enabled (global)")


def uninstrument_httpx() -> None:
    """Reverse global httpx auto-instrumentation.

    Primarily useful in tests to avoid leaking instrumentation state between
    test cases.
    """
    global _auto_instrumented
    if not _auto_instrumented:
        return
    HTTPXClientInstrumentor().uninstrument()
    _auto_instrumented = False
    logger.debug("httpx auto-instrumentation disabled")


def instrument_client(
    client: httpx.AsyncClient,
    *,
    tracer_provider: trace.TracerProvider | None = None,
) -> httpx.AsyncClient:
    """Instrument a specific ``httpx.AsyncClient`` instance.

    Unlike :func:`auto_instrument_httpx`, this targets a single client
    rather than monkey-patching the class.

    Parameters
    ----------
    client:
        The async client to instrument.
    tracer_provider:
        Optional explicit tracer provider.  When ``None`` the global
        provider is used.

    Returns
    -------
    httpx.AsyncClient
        The same *client* reference (instrumented in-place).
    """
    HTTPXClientInstrumentor.instrument_client(
        client,
        tracer_provider=tracer_provider,
    )
    return client


def create_collector_span(
    operation: str,
    *,
    source_portal: str,
    url: str,
    http_method: str = "GET",
    attempt: int = 1,
) -> trace.Span:
    """Start a new span for a collector HTTP operation.

    The span is created but **not** ended -- callers must use it as a context
    manager (``with create_collector_span(...) as span:``) or call
    ``span.end()`` explicitly.

    Parameters
    ----------
    operation:
        Human-readable operation name (e.g. ``"fetch_page"``).
    source_portal:
        Name of the upstream data source (e.g. ``"ura"`` or ``"hdb"``).
    url:
        The target URL being requested.
    http_method:
        HTTP method (default ``"GET"``).
    attempt:
        Retry attempt number (1-based).

    Returns
    -------
    opentelemetry.trace.Span
        An active span with collector attributes pre-set.
    """
    tracer = trace.get_tracer(_TRACER_NAME)
    span = tracer.start_span(
        name=f"collector.{operation}",
        attributes={
            "collector.source_portal": source_portal,
            "http.url": url,
            "http.method": http_method,
            "collector.retry_attempt": attempt,
        },
    )
    return span


def enrich_span(
    span: trace.Span,
    *,
    status_code: int | None = None,
    listing_count: int | None = None,
    error: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    """Add post-response attributes to an existing collector span.

    Parameters
    ----------
    span:
        The span to enrich.
    status_code:
        HTTP response status code.
    listing_count:
        Number of listings extracted from the response (where available).
    error:
        An error message, if the request failed.  Setting this also marks
        the span status as ERROR.
    extra:
        Arbitrary additional attributes.
    """
    if not span.is_recording():
        return

    if status_code is not None:
        span.set_attribute("http.status_code", status_code)

    if listing_count is not None:
        span.set_attribute("collector.listing_count", listing_count)

    if extra:
        for key, value in extra.items():
            span.set_attribute(key, value)

    if error is not None:
        span.set_attribute("error.message", error)
        span.set_status(StatusCode.ERROR, error)
    elif status_code is not None and status_code < 400:
        span.set_status(StatusCode.OK)
