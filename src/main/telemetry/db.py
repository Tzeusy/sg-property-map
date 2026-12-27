"""SQLAlchemy OpenTelemetry instrumentation.

Instruments SQLAlchemy engines to produce DB spans with query type, table name,
and duration.  Also registers an observable gauge for connection pool size.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

from main.telemetry.setup import _is_enabled, get_meter

if TYPE_CHECKING:
    from collections.abc import Sequence

    from opentelemetry.metrics import CallbackOptions, Observation
    from sqlalchemy import Engine

logger = logging.getLogger(__name__)

# Track instrumented engines so we can register pool gauges without duplication.
_instrumented_engines: list[Engine] = []


def instrument_engine(engine: Engine) -> None:
    """Instrument a SQLAlchemy engine for OpenTelemetry tracing and metrics.

    Produces DB spans that include ``db.statement``, ``db.system``, and
    ``db.name`` attributes (query type, table name, and duration are recorded
    automatically by the upstream instrumentor).

    When telemetry is disabled this function is a no-op.

    Parameters
    ----------
    engine:
        A **synchronous** SQLAlchemy ``Engine``.  For async engines pass
        ``async_engine.sync_engine``.
    """
    if not _is_enabled():
        logger.debug("Telemetry disabled — skipping SQLAlchemy instrumentation")
        return

    SQLAlchemyInstrumentor().instrument(engine=engine)
    logger.info("SQLAlchemy engine instrumented for OpenTelemetry tracing")

    if engine not in _instrumented_engines:
        _instrumented_engines.append(engine)
        _register_pool_gauge(engine)


def _register_pool_gauge(engine: Engine) -> None:
    """Register an observable gauge that reports the connection pool size.

    The gauge emits observations for ``pool_size`` (configured capacity),
    ``checked_out`` (currently in use), ``checked_in`` (idle in pool),
    and ``overflow`` (connections beyond ``pool_size``).

    Non-QueuePool backends (e.g. ``StaticPool`` or ``NullPool``) lack pool
    metrics — in those cases the gauge callback simply returns nothing.
    """
    meter = get_meter("main.telemetry.db")

    def _pool_observations(
        options: CallbackOptions,
    ) -> Sequence[Observation]:
        from opentelemetry.metrics import Observation as Obs

        pool = engine.pool
        results: list[Obs] = []

        # QueuePool exposes callable size(), checkedout(), checkedin(), overflow().
        # Other pool types (for example StaticPool and NullPool) lack these.
        if not callable(getattr(pool, "checkedout", None)):
            return results

        from sqlalchemy.pool import QueuePool

        qpool: QueuePool = pool  # type: ignore[assignment]
        results.append(
            Obs(qpool.size(), {"db.pool.state": "pool_size"}),
        )
        results.append(
            Obs(qpool.checkedout(), {"db.pool.state": "checked_out"}),
        )
        results.append(
            Obs(qpool.checkedin(), {"db.pool.state": "checked_in"}),
        )
        results.append(
            Obs(qpool.overflow(), {"db.pool.state": "overflow"}),
        )
        return results

    meter.create_observable_gauge(
        name="db.client.connection.pool.size",
        callbacks=[_pool_observations],
        unit="connections",
        description="Number of connections in the SQLAlchemy connection pool",
    )
    logger.info("Registered db.client.connection.pool.size gauge")


def uninstrument() -> None:
    """Remove SQLAlchemy instrumentation (mainly for test teardown)."""
    SQLAlchemyInstrumentor().uninstrument()
    _instrumented_engines.clear()
