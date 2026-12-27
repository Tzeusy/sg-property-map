"""OpenTelemetry SDK initialization.

Configures TracerProvider, MeterProvider, LoggerProvider, and OTLP
exporters based on environment variables and the application Settings.
When telemetry is disabled (``ENABLE_TELEMETRY`` is falsy) every call
is a no-op and no SDK resources are allocated.

The LGTM stack integration works as follows:
- Traces are exported via OTLP HTTP to Alloy, which routes them to Tempo.
- Metrics are exported via OTLP HTTP to Alloy, which routes them to Prometheus.
- Logs are exported via OTLP HTTP to Alloy, which routes them to Loki.
  A stdlib ``logging.Handler`` bridge forwards structlog/stdlib log records
  to the OTEL ``LoggerProvider`` for export.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from opentelemetry import metrics, trace

if TYPE_CHECKING:
    from opentelemetry.metrics import Meter
    from opentelemetry.trace import Tracer

logger = logging.getLogger(__name__)

# Module-level state tracking.
_initialized: bool = False
_enabled: bool = False


def _is_enabled() -> bool:
    """Return whether telemetry was successfully initialized and is active."""
    return _initialized and _enabled


def init_telemetry(
    *,
    enable: bool = True,
    service_name: str = "property-agent",
    service_version: str = "0.1.0",
    environment: str = "development",
    otlp_endpoint: str = "http://localhost:4318",
) -> bool:
    """Bootstrap OpenTelemetry SDK.

    Parameters
    ----------
    enable:
        Master switch.  When ``False`` the function returns immediately
        and all tracing / metrics / log export calls remain no-ops.
    service_name:
        Value for the ``service.name`` resource attribute.
    service_version:
        Value for the ``service.version`` resource attribute.
    environment:
        Value for the ``deployment.environment`` resource attribute
        (semantic convention).  Typically ``"development"``,
        ``"staging"``, or ``"production"``.
    otlp_endpoint:
        OTLP collector endpoint (used for traces, metrics, and logs).

    Returns
    -------
    bool
        ``True`` when the SDK was initialized; ``False`` when skipped.
    """
    global _initialized, _enabled

    if _initialized:
        logger.debug("Telemetry already initialized, skipping")
        return _enabled

    if not enable:
        logger.info("Telemetry disabled (ENABLE_TELEMETRY is not set or false)")
        _initialized = True
        _enabled = False
        return False

    # Import SDK components only when actually needed so that a disabled
    # deployment never pays the import cost.
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version,
            "deployment.environment": environment,
        }
    )

    # --- Tracing ---
    tracer_provider = TracerProvider(resource=resource)
    span_exporter = OTLPSpanExporter(endpoint=f"{otlp_endpoint}/v1/traces")
    tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))
    trace.set_tracer_provider(tracer_provider)

    # --- Metrics ---
    metric_exporter = OTLPMetricExporter(endpoint=f"{otlp_endpoint}/v1/metrics")
    metric_reader = PeriodicExportingMetricReader(metric_exporter)
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
    metrics.set_meter_provider(meter_provider)

    # --- Logs (OTLP export to Alloy → Loki) ---
    log_exporter = OTLPLogExporter(endpoint=f"{otlp_endpoint}/v1/logs")
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))

    # Bridge stdlib logging → OTEL LoggerProvider so that structlog-formatted
    # log records are also exported via OTLP to Loki through Alloy.
    otel_log_handler = LoggingHandler(
        level=logging.NOTSET,
        logger_provider=logger_provider,
    )
    logging.getLogger().addHandler(otel_log_handler)

    # --- httpx auto-instrumentation ---
    from main.telemetry.httpx_instrumentation import auto_instrument_httpx

    auto_instrument_httpx()

    _initialized = True
    _enabled = True
    logger.info(
        "Telemetry initialized: service=%s version=%s env=%s endpoint=%s",
        service_name,
        service_version,
        environment,
        otlp_endpoint,
    )
    return True


def init_telemetry_from_settings() -> bool:
    """Initialize telemetry from the application Settings singleton.

    Convenience wrapper that reads configuration from ``get_settings()``.
    """
    from main.config.settings import get_settings

    settings = get_settings()
    return init_telemetry(
        enable=settings.enable_telemetry,
        service_name=settings.otel_service_name,
        service_version=settings.otel_service_version,
        environment=settings.environment,
        otlp_endpoint=settings.otel_exporter_otlp_endpoint,
    )


def get_tracer(name: str = __name__) -> Tracer:
    """Return a tracer instance.

    When telemetry is disabled this returns the global no-op tracer.
    """
    return trace.get_tracer(name)


def get_meter(name: str = __name__) -> Meter:
    """Return a meter instance.

    When telemetry is disabled this returns the global no-op meter.
    """
    return metrics.get_meter(name)


def shutdown_telemetry() -> None:
    """Flush and shut down the SDK providers (tracer, meter, logger).

    Safe to call even when telemetry was never initialized.
    """
    global _initialized, _enabled

    if not _enabled:
        _initialized = False
        return

    provider = trace.get_tracer_provider()
    if hasattr(provider, "shutdown"):
        provider.shutdown()  # type: ignore[attr-defined]

    meter_provider = metrics.get_meter_provider()
    if hasattr(meter_provider, "shutdown"):
        meter_provider.shutdown()  # type: ignore[attr-defined]

    # Shut down the OTEL log bridge handler and its LoggerProvider.
    from opentelemetry.sdk._logs import LoggingHandler

    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, LoggingHandler):
            lp = handler._logger_provider
            if hasattr(lp, "shutdown"):
                lp.shutdown()  # type: ignore[call-non-callable]
            root.removeHandler(handler)

    _initialized = False
    _enabled = False
    logger.info("Telemetry shut down")


def reset_telemetry_state() -> None:
    """Reset module-level initialization state (for testing only)."""
    global _initialized, _enabled
    _initialized = False
    _enabled = False
