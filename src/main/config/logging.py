"""Structured logging configuration using structlog.

Provides a centralized logging setup that:
- Uses JSON output in production, pretty console output in development
- Integrates with the stdlib logging module so existing `logging.getLogger()`
  calls produce structured output automatically
- Supports binding contextual metadata (run_id, agent_name, portal, etc.)
- Injects correlation IDs from the telemetry context into every log event
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

# Module-level state to avoid double-initialisation.
_configured: bool = False


def _add_correlation_id(
    logger: Any,
    method_name: str,
    event_dict: dict[str, Any],
) -> dict[str, Any]:
    """Inject the active correlation ID into every log event.

    Reads from the telemetry context module. If no correlation ID is set
    (e.g. outside a pipeline run or HTTP request), the key is omitted.
    """
    if "correlation_id" not in event_dict:
        try:
            from main.telemetry.context import get_correlation_id

            cid = get_correlation_id()
            if cid is not None:
                event_dict["correlation_id"] = cid
        except Exception:  # pragma: no cover — guard against import cycles at startup
            pass
    return event_dict


def _add_log_level_upper(
    logger: Any,
    method_name: str,
    event_dict: dict[str, Any],
) -> dict[str, Any]:
    """Normalise the ``level`` key to uppercase (INFO, DEBUG, etc.)."""
    if "level" in event_dict:
        event_dict["level"] = event_dict["level"].upper()
    return event_dict


def setup_logging(
    *,
    log_level: str | None = None,
    json_output: bool | None = None,
    environment: str | None = None,
) -> None:
    """Configure structlog and stdlib logging for the application.

    This function is idempotent: calling it more than once is a no-op.

    When OpenTelemetry telemetry is later initialized (via ``init_telemetry``),
    the OTEL ``LoggingHandler`` is added to the root logger automatically.
    This function only sets up the stderr handler and structlog configuration;
    the OTEL log bridge is wired separately so that ``setup_logging`` does not
    depend on the telemetry module.

    Parameters
    ----------
    log_level:
        Root log level (``"DEBUG"``, ``"INFO"``, ``"WARNING"``, etc.).
        When ``None``, defaults to ``get_settings().log_level``.
    json_output:
        If ``True``, use JSON rendering; if ``False``, use coloured console.
        When ``None`` (the default), JSON is used for ``production`` and
        ``staging`` environments, and console output is used otherwise.
    environment:
        The runtime environment name.  When ``None``, defaults to
        ``get_settings().environment``.  Used to auto-select ``json_output``
        when it is not explicitly set.
    """
    global _configured
    if _configured:
        return

    if log_level is None or (json_output is None and environment is None):
        from main.config.settings import get_settings

        settings = get_settings()
        resolved_log_level = settings.log_level if log_level is None else log_level
        resolved_environment = settings.environment if environment is None else environment
    else:
        resolved_log_level = log_level
        resolved_environment = environment or ""

    if json_output is None:
        json_output = resolved_environment.lower() in ("production", "staging")

    # Shared processors applied to every log event (both structlog and
    # stdlib-originated events).
    shared_processors: list[structlog.types.Processor] = [  # type: ignore[assignment]
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        _add_log_level_upper,
        _add_correlation_id,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if json_output:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(
            exception_formatter=structlog.dev.plain_traceback,
        )

    # Configure structlog itself.
    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Configure the stdlib root logger so that existing `logging.getLogger()`
    # calls are rendered through structlog processors.
    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
        foreign_pre_chain=shared_processors,
    )

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(getattr(logging, resolved_log_level.upper(), logging.INFO))

    # Quieten noisy third-party loggers.
    for noisy in ("httpx", "httpcore", "uvicorn.access", "opentelemetry"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True


def get_logger(name: str | None = None, **initial_bindings: Any) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger, optionally pre-bound with context fields.

    Parameters
    ----------
    name:
        Logger name (typically ``__name__``).  Passed to structlog's
        logger factory so it appears in the ``logger`` field of each event.
    **initial_bindings:
        Key-value pairs bound to every event emitted by the returned logger
        (e.g. ``agent_name="collector"``, ``source="ura"``).

    Returns
    -------
    structlog.stdlib.BoundLogger
        A bound structlog logger instance.
    """
    return structlog.get_logger(name, **initial_bindings)


def reset_logging_state() -> None:
    """Reset module-level configuration state (for testing only)."""
    global _configured
    _configured = False
