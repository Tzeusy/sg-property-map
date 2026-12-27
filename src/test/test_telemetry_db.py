"""Tests for SQLAlchemy OpenTelemetry instrumentation (main.telemetry.db)."""

from __future__ import annotations

import contextlib
from unittest.mock import MagicMock, patch

import pytest
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from sqlalchemy import create_engine as sa_create_engine
from sqlalchemy.pool import NullPool, QueuePool

from main.telemetry import db as telemetry_db
from main.telemetry.db import (
    _instrumented_engines,
    _register_pool_gauge,
    instrument_engine,
    uninstrument,
)

_POSTGRES_SYNC_URL = (
    "postgresql+psycopg://property_agent:property_agent@localhost:54321/postgres"
)
_POSTGRES_ASYNC_URL = (
    "postgresql+asyncpg://property_agent:property_agent@localhost:54321/postgres"
)


@pytest.fixture(autouse=True)
def _clean_instrumented_engines():
    """Ensure the module-level list is clean before/after each test."""
    _instrumented_engines.clear()
    yield
    # Uninstrument to avoid side-effects between tests.
    with contextlib.suppress(Exception):
        SQLAlchemyInstrumentor().uninstrument()
    _instrumented_engines.clear()


# ---------------------------------------------------------------------------
# instrument_engine
# ---------------------------------------------------------------------------


class TestInstrumentEngineDisabled:
    """When telemetry is disabled, instrument_engine should be a no-op."""

    @patch.object(telemetry_db, "_is_enabled", return_value=False)
    def test_noop_when_disabled(self, _mock_enabled):
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        instrument_engine(engine)
        assert len(_instrumented_engines) == 0


class TestInstrumentEngineEnabled:
    """When telemetry is enabled, instrument_engine should wire up tracing."""

    @patch.object(telemetry_db, "_is_enabled", return_value=True)
    def test_engine_added_to_list(self, _mock_enabled):
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        with patch.object(SQLAlchemyInstrumentor, "instrument"):
            instrument_engine(engine)
        assert engine in _instrumented_engines

    @patch.object(telemetry_db, "_is_enabled", return_value=True)
    def test_duplicate_engine_not_added_twice(self, _mock_enabled):
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        with patch.object(SQLAlchemyInstrumentor, "instrument"):
            instrument_engine(engine)
            instrument_engine(engine)
        assert _instrumented_engines.count(engine) == 1

    @patch.object(telemetry_db, "_is_enabled", return_value=True)
    def test_instrumentor_called_with_engine(self, _mock_enabled):
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        with patch.object(SQLAlchemyInstrumentor, "instrument") as mock_inst:
            instrument_engine(engine)
        mock_inst.assert_called_once_with(engine=engine)


# ---------------------------------------------------------------------------
# _register_pool_gauge
# ---------------------------------------------------------------------------


class TestPoolGauge:
    """Verify the observable gauge registration and callbacks."""

    def test_gauge_registered(self):
        mock_meter = MagicMock()
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        with patch.object(telemetry_db, "get_meter", return_value=mock_meter):
            _register_pool_gauge(engine)
        mock_meter.create_observable_gauge.assert_called_once()
        call_kwargs = mock_meter.create_observable_gauge.call_args
        assert call_kwargs.kwargs["name"] == "db.client.connection.pool.size"
        assert call_kwargs.kwargs["unit"] == "connections"

    def test_gauge_callback_returns_empty_for_non_queuepool(self):
        """Non-QueuePool engines should not emit pool metric observations."""
        mock_meter = MagicMock()
        engine = sa_create_engine(_POSTGRES_SYNC_URL, poolclass=NullPool)
        with patch.object(telemetry_db, "get_meter", return_value=mock_meter):
            _register_pool_gauge(engine)

        # Extract the callback from the gauge registration call.
        call_kwargs = mock_meter.create_observable_gauge.call_args
        callbacks = call_kwargs.kwargs["callbacks"]
        assert len(callbacks) == 1

        # NullPool lacks checkedout()/checkedin()/overflow() methods.
        callback = callbacks[0]
        observations = callback(MagicMock())
        assert observations == []

    def test_gauge_callback_returns_observations_for_queuepool(self):
        """A QueuePool-backed engine should produce pool metric observations."""
        mock_meter = MagicMock()
        engine = sa_create_engine(
            _POSTGRES_SYNC_URL,
            pool_size=5,
            max_overflow=2,
            poolclass=QueuePool,
        )
        with patch.object(telemetry_db, "get_meter", return_value=mock_meter):
            _register_pool_gauge(engine)

        call_kwargs = mock_meter.create_observable_gauge.call_args
        callback = call_kwargs.kwargs["callbacks"][0]
        observations = callback(MagicMock())

        # Should have 4 observations: pool_size, checked_out, checked_in, overflow.
        assert len(observations) == 4
        states = {obs.attributes["db.pool.state"] for obs in observations}
        assert states == {"pool_size", "checked_out", "checked_in", "overflow"}


# ---------------------------------------------------------------------------
# uninstrument
# ---------------------------------------------------------------------------


class TestUninstrument:
    """Verify cleanup."""

    @patch.object(telemetry_db, "_is_enabled", return_value=True)
    def test_clears_tracked_engines(self, _mock_enabled):
        engine = sa_create_engine(_POSTGRES_SYNC_URL)
        with patch.object(SQLAlchemyInstrumentor, "instrument"):
            instrument_engine(engine)
        assert len(_instrumented_engines) == 1
        uninstrument()
        assert len(_instrumented_engines) == 0


# ---------------------------------------------------------------------------
# Integration: create_engine hooks instrument_engine
# ---------------------------------------------------------------------------


class TestCreateEngineIntegration:
    """Verify that main.db.session.create_engine invokes instrument_engine."""

    @patch.object(telemetry_db, "_is_enabled", return_value=True)
    def test_create_engine_instruments(self, _mock_enabled):
        from main.db.session import create_engine as app_create_engine

        with patch.object(SQLAlchemyInstrumentor, "instrument"):
            engine = app_create_engine(_POSTGRES_ASYNC_URL)
        assert engine.sync_engine in _instrumented_engines

    @patch.object(telemetry_db, "_is_enabled", return_value=False)
    def test_create_engine_skips_when_disabled(self, _mock_enabled):
        from main.db.session import create_engine as app_create_engine

        engine = app_create_engine(_POSTGRES_ASYNC_URL)
        assert engine.sync_engine not in _instrumented_engines
