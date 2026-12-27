"""Tests for OpenTelemetry httpx instrumentation of collector HTTP calls.

Verifies that:
- Spans are created with the expected collector-specific attributes.
- The enrich_span helper correctly sets status codes, listing counts, and errors.
- The auto-instrumentation toggle works correctly.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from main.telemetry.httpx_instrumentation import (
    _TRACER_NAME,
    auto_instrument_httpx,
    create_collector_span,
    enrich_span,
    uninstrument_httpx,
)

# ---------------------------------------------------------------------------
# Module-scoped OTel provider (avoids "Overriding TracerProvider" warnings)
# ---------------------------------------------------------------------------

_exporter = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(_exporter))
# Set the provider once at module import; all tests share this provider.
trace.set_tracer_provider(_provider)


def _span_attrs(span: Any) -> dict[str, Any]:
    """Extract span attributes as a plain dict (avoids ty no-matching-overload)."""
    return {k: v for k, v in span.attributes.items()}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _clear_spans():
    """Clear exported spans before each test."""
    _exporter.clear()
    yield
    _exporter.clear()


# ---------------------------------------------------------------------------
# create_collector_span tests
# ---------------------------------------------------------------------------


class TestCreateCollectorSpan:
    """Tests for the create_collector_span helper function."""

    def test_creates_span_with_attributes(self) -> None:
        """create_collector_span produces a span with the expected attributes."""
        span = create_collector_span(
            "test_op",
            source_portal="URA",
            url="https://eservice.ura.gov.sg/uraDataService/invokeUraDS/v1",
            http_method="GET",
            attempt=2,
        )
        span.end()

        spans = _exporter.get_finished_spans()
        assert len(spans) == 1
        s = spans[0]
        assert s.name == "collector.test_op"
        attrs = _span_attrs(s)
        assert attrs["collector.source_portal"] == "URA"
        assert attrs["http.url"] == "https://eservice.ura.gov.sg/uraDataService/invokeUraDS/v1"
        assert attrs["http.method"] == "GET"
        assert attrs["collector.retry_attempt"] == 2

    def test_default_http_method_is_get(self) -> None:
        """create_collector_span defaults http_method to GET."""
        span = create_collector_span(
            "op",
            source_portal="HDB",
            url="https://data.gov.sg",
        )
        span.end()

        spans = _exporter.get_finished_spans()
        assert len(spans) == 1
        assert _span_attrs(spans[0])["http.method"] == "GET"

    def test_default_attempt_is_one(self) -> None:
        """create_collector_span defaults attempt to 1."""
        span = create_collector_span(
            "op",
            source_portal="OneMap",
            url="https://www.onemap.gov.sg",
        )
        span.end()

        spans = _exporter.get_finished_spans()
        assert len(spans) == 1
        assert _span_attrs(spans[0])["collector.retry_attempt"] == 1


# ---------------------------------------------------------------------------
# enrich_span tests
# ---------------------------------------------------------------------------


class TestEnrichSpan:
    """Tests for the enrich_span helper function."""

    def test_sets_status_code(self) -> None:
        """enrich_span adds http.status_code attribute."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, status_code=200)

        spans = _exporter.get_finished_spans()
        assert len(spans) == 1
        assert _span_attrs(spans[0])["http.status_code"] == 200

    def test_sets_listing_count(self) -> None:
        """enrich_span adds collector.listing_count attribute."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, listing_count=42)

        spans = _exporter.get_finished_spans()
        assert len(spans) == 1
        assert _span_attrs(spans[0])["collector.listing_count"] == 42

    def test_sets_error(self) -> None:
        """enrich_span marks span as ERROR with error message."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, error="Connection refused")

        spans = _exporter.get_finished_spans()
        s = spans[0]
        assert _span_attrs(s)["error.message"] == "Connection refused"
        assert s.status.status_code == StatusCode.ERROR

    def test_sets_ok_on_success(self) -> None:
        """enrich_span sets OK status when status_code < 400 and no error."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, status_code=200)

        spans = _exporter.get_finished_spans()
        assert spans[0].status.status_code == StatusCode.OK

    def test_no_ok_on_4xx(self) -> None:
        """enrich_span does not set OK when status_code >= 400."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, status_code=404)

        spans = _exporter.get_finished_spans()
        assert spans[0].status.status_code != StatusCode.OK

    def test_extra_attributes(self) -> None:
        """enrich_span adds extra attributes to the span."""
        tracer = trace.get_tracer(_TRACER_NAME)
        with tracer.start_as_current_span("test") as span:
            enrich_span(span, extra={"custom.key": "custom-value"})

        spans = _exporter.get_finished_spans()
        assert _span_attrs(spans[0])["custom.key"] == "custom-value"

    def test_noop_on_non_recording_span(self) -> None:
        """enrich_span is a no-op on non-recording (invalid) spans."""
        span = trace.INVALID_SPAN
        # Should not raise even though the span is not recording.
        enrich_span(span, status_code=200, listing_count=10, error="oops")


# ---------------------------------------------------------------------------
# Auto-instrumentation toggle
# ---------------------------------------------------------------------------


class TestAutoInstrument:
    """Tests for the auto_instrument_httpx / uninstrument_httpx toggle."""

    def test_auto_instrument_and_uninstrument(self) -> None:
        """auto_instrument_httpx enables global instrumentation; uninstrument reverses it."""
        from main.telemetry import httpx_instrumentation as mod

        # Ensure clean state.
        mod._auto_instrumented = False

        auto_instrument_httpx()
        assert mod._auto_instrumented is True

        # Calling again should be a no-op.
        auto_instrument_httpx()
        assert mod._auto_instrumented is True

        uninstrument_httpx()
        assert mod._auto_instrumented is False

        # Calling uninstrument again should be a no-op.
        uninstrument_httpx()
        assert mod._auto_instrumented is False

    def test_init_telemetry_calls_auto_instrument(self) -> None:
        """init_telemetry with enable=True triggers httpx auto-instrumentation."""
        from main.telemetry.setup import init_telemetry, reset_telemetry_state

        reset_telemetry_state()

        with patch(
            "main.telemetry.httpx_instrumentation.auto_instrument_httpx"
        ) as mock_auto:
            init_telemetry(enable=True)
            mock_auto.assert_called_once()

        reset_telemetry_state()
