"""OpenTelemetry bootstrap and correlation-ID propagation for property-agent."""

from main.telemetry.context import (
    CORRELATION_ID_BAGGAGE_KEY,
    clear_correlation_id,
    generate_correlation_id,
    get_correlation_id,
    pipeline_root_span,
    pipeline_step_span,
    set_correlation_id,
)
from main.telemetry.db import (
    instrument_engine,
)
from main.telemetry.db import (
    uninstrument as uninstrument_db,
)
from main.telemetry.httpx_instrumentation import (
    auto_instrument_httpx,
    create_collector_span,
    enrich_span,
    instrument_client,
    uninstrument_httpx,
)
from main.telemetry.setup import (
    get_meter,
    get_tracer,
    init_telemetry,
    init_telemetry_from_settings,
    shutdown_telemetry,
)

__all__ = [
    "CORRELATION_ID_BAGGAGE_KEY",
    "auto_instrument_httpx",
    "clear_correlation_id",
    "create_collector_span",
    "enrich_span",
    "generate_correlation_id",
    "get_correlation_id",
    "get_meter",
    "get_tracer",
    "init_telemetry",
    "init_telemetry_from_settings",
    "instrument_client",
    "instrument_engine",
    "pipeline_root_span",
    "pipeline_step_span",
    "set_correlation_id",
    "shutdown_telemetry",
    "uninstrument_db",
    "uninstrument_httpx",
]
