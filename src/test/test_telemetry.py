"""Tests for the telemetry module (OTel SDK bootstrap + correlation IDs)."""

from __future__ import annotations

import logging
import re
from unittest.mock import patch

from opentelemetry import baggage, metrics, trace

from main.telemetry.context import (
    CORRELATION_ID_BAGGAGE_KEY,
    clear_correlation_id,
    generate_correlation_id,
    get_correlation_id,
    set_correlation_id,
)
from main.telemetry.setup import (
    _is_enabled,
    get_meter,
    get_tracer,
    init_telemetry,
    reset_telemetry_state,
    shutdown_telemetry,
)

# UUIDv7 regex: 8-4-4-4-12 hex with version nibble = 7
_UUID_V7_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


# ---------------------------------------------------------------------------
# Correlation ID tests
# ---------------------------------------------------------------------------


class TestCorrelationId:
    """Tests for UUIDv7 correlation ID generation and propagation."""

    def test_generate_correlation_id_is_uuid_v7(self) -> None:
        """generate_correlation_id returns a valid UUIDv7 string."""
        cid = generate_correlation_id()
        assert _UUID_V7_RE.match(cid), f"Not a valid UUIDv7: {cid}"

    def test_generate_correlation_id_unique(self) -> None:
        """Two successive calls produce different IDs."""
        a = generate_correlation_id()
        b = generate_correlation_id()
        assert a != b

    def test_generate_correlation_id_time_ordered(self) -> None:
        """UUIDv7 IDs sort chronologically."""
        ids = [generate_correlation_id() for _ in range(10)]
        assert ids == sorted(ids)

    def test_set_and_get_correlation_id(self) -> None:
        """set_correlation_id stores a value retrievable via get_correlation_id."""
        cid = generate_correlation_id()
        set_correlation_id(cid)
        assert get_correlation_id() == cid

    def test_set_correlation_id_auto_generates(self) -> None:
        """set_correlation_id with no argument generates a fresh UUIDv7."""
        set_correlation_id()
        cid = get_correlation_id()
        assert cid is not None
        assert _UUID_V7_RE.match(cid)

    def test_clear_correlation_id(self) -> None:
        """clear_correlation_id removes the contextvar value."""
        set_correlation_id()
        assert get_correlation_id() is not None
        clear_correlation_id()
        # After clear, the contextvar is None; baggage may still hold
        # the old value (OTel baggage is immutable per context).
        # The contextvar is the authoritative local source after clear.
        from main.telemetry.context import _correlation_id_var

        assert _correlation_id_var.get() is None

    def test_set_correlation_id_attaches_baggage(self) -> None:
        """The correlation ID is propagated via OTel baggage."""
        cid = "test-fixed-id-1234"
        set_correlation_id(cid)
        value = baggage.get_baggage(CORRELATION_ID_BAGGAGE_KEY)
        assert value == cid

    def test_baggage_key_constant(self) -> None:
        """The baggage key constant has the expected value."""
        assert CORRELATION_ID_BAGGAGE_KEY == "correlation_id"


# ---------------------------------------------------------------------------
# Telemetry setup tests
# ---------------------------------------------------------------------------


class TestTelemetrySetup:
    """Tests for OTel SDK initialization and teardown."""

    def setup_method(self) -> None:
        """Reset telemetry state before each test."""
        reset_telemetry_state()

    def teardown_method(self) -> None:
        """Clean up after each test."""
        reset_telemetry_state()

    def test_init_telemetry_disabled_by_default(self) -> None:
        """init_telemetry returns False when enable=False."""
        result = init_telemetry(enable=False)
        assert result is False

    def test_is_enabled_false_when_disabled(self) -> None:
        """_is_enabled reports False when telemetry is not active."""
        init_telemetry(enable=False)
        assert _is_enabled() is False

    def test_init_telemetry_enabled(self) -> None:
        """init_telemetry returns True when enable=True."""
        result = init_telemetry(
            enable=True,
            service_name="test-service",
            service_version="0.0.1",
            otlp_endpoint="http://localhost:4318",
        )
        assert result is True
        assert _is_enabled() is True

    def test_init_telemetry_idempotent(self) -> None:
        """Calling init_telemetry twice does not re-initialize."""
        init_telemetry(enable=True)
        # Second call should skip and return the same enabled state.
        result = init_telemetry(enable=True)
        assert result is True

    def test_init_telemetry_sets_tracer_provider(self) -> None:
        """After init with enable=True, a real TracerProvider is installed."""
        from opentelemetry.sdk.trace import TracerProvider

        init_telemetry(enable=True)
        provider = trace.get_tracer_provider()
        # The proxy wraps the real provider — unwrap if needed.
        actual = getattr(provider, "_real_tracer_provider", provider)
        assert isinstance(actual, TracerProvider)

    def test_init_telemetry_sets_meter_provider(self) -> None:
        """After init with enable=True, a real MeterProvider is installed."""
        from opentelemetry.sdk.metrics import MeterProvider

        init_telemetry(enable=True)
        provider = metrics.get_meter_provider()
        # The proxy wraps the real provider — unwrap if needed.
        actual = getattr(provider, "_real_meter_provider", provider)
        assert isinstance(actual, MeterProvider)

    def test_get_tracer_returns_tracer(self) -> None:
        """get_tracer returns a Tracer instance (no-op or real)."""
        tracer = get_tracer("test")
        assert tracer is not None
        # Should have start_span method.
        assert hasattr(tracer, "start_span")

    def test_get_meter_returns_meter(self) -> None:
        """get_meter returns a Meter instance (no-op or real)."""
        meter = get_meter("test")
        assert meter is not None
        # Should have create_counter method.
        assert hasattr(meter, "create_counter")

    def test_shutdown_telemetry_noop_when_disabled(self) -> None:
        """shutdown_telemetry is safe to call when telemetry was never enabled."""
        init_telemetry(enable=False)
        shutdown_telemetry()
        assert _is_enabled() is False

    def test_shutdown_telemetry_clears_state(self) -> None:
        """shutdown_telemetry resets initialization state."""
        init_telemetry(enable=True)
        assert _is_enabled() is True
        shutdown_telemetry()
        assert _is_enabled() is False

    def test_init_telemetry_from_settings_disabled(self) -> None:
        """init_telemetry_from_settings respects enable_telemetry=False."""
        from main.config.settings import Settings

        mock_settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            enable_telemetry=False,
        )
        with patch("main.config.settings.get_settings", return_value=mock_settings):
            from main.telemetry.setup import init_telemetry_from_settings

            result = init_telemetry_from_settings()
            assert result is False

    def test_init_telemetry_from_settings_enabled(self) -> None:
        """init_telemetry_from_settings initializes when enabled in settings."""
        from main.config.settings import Settings

        mock_settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            enable_telemetry=True,
            otel_service_name="test-svc",
            otel_service_version="1.2.3",
            otel_exporter_otlp_endpoint="http://collector:4318",
        )
        with patch("main.config.settings.get_settings", return_value=mock_settings):
            from main.telemetry.setup import init_telemetry_from_settings

            result = init_telemetry_from_settings()
            assert result is True

    def test_init_telemetry_sets_deployment_environment(self) -> None:
        """init_telemetry sets deployment.environment on the Resource."""
        from opentelemetry.sdk.resources import Resource

        original_create = Resource.create
        captured: dict = {}

        def _capture_resource(attrs, *args, **kwargs):
            captured.update(attrs)
            return original_create(attrs, *args, **kwargs)

        with patch.object(Resource, "create", side_effect=_capture_resource):
            init_telemetry(enable=True, environment="staging")

        assert captured.get("deployment.environment") == "staging"

    def test_init_telemetry_default_environment_is_development(self) -> None:
        """The default environment resource attribute is 'development'."""
        from opentelemetry.sdk.resources import Resource

        original_create = Resource.create
        captured: dict = {}

        def _capture_resource(attrs, *args, **kwargs):
            captured.update(attrs)
            return original_create(attrs, *args, **kwargs)

        with patch.object(Resource, "create", side_effect=_capture_resource):
            init_telemetry(enable=True)

        assert captured.get("deployment.environment") == "development"

    def test_init_telemetry_installs_otel_log_handler(self) -> None:
        """init_telemetry adds an OTEL LoggingHandler to the root logger."""
        from opentelemetry.sdk._logs import LoggingHandler

        init_telemetry(enable=True)
        root = logging.getLogger()
        otel_handlers = [h for h in root.handlers if isinstance(h, LoggingHandler)]
        assert len(otel_handlers) >= 1, "Expected at least one OTEL LoggingHandler"

    def test_shutdown_removes_otel_log_handler(self) -> None:
        """shutdown_telemetry removes the OTEL LoggingHandler from root logger."""
        from opentelemetry.sdk._logs import LoggingHandler

        init_telemetry(enable=True)
        root = logging.getLogger()
        assert any(isinstance(h, LoggingHandler) for h in root.handlers)

        shutdown_telemetry()
        otel_handlers = [h for h in root.handlers if isinstance(h, LoggingHandler)]
        assert len(otel_handlers) == 0, "OTEL handler should be removed after shutdown"

    def test_init_telemetry_from_settings_passes_environment(self) -> None:
        """init_telemetry_from_settings passes the environment from Settings."""
        from opentelemetry.sdk.resources import Resource

        from main.config.settings import Settings

        mock_settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            enable_telemetry=True,
            environment="production",
            otel_exporter_otlp_endpoint="http://collector:4318",
        )
        original_create = Resource.create
        captured: dict = {}

        def _capture_resource(attrs, *args, **kwargs):
            captured.update(attrs)
            return original_create(attrs, *args, **kwargs)

        with (
            patch("main.config.settings.get_settings", return_value=mock_settings),
            patch.object(Resource, "create", side_effect=_capture_resource),
        ):
            from main.telemetry.setup import init_telemetry_from_settings

            result = init_telemetry_from_settings()
            assert result is True

        assert captured.get("deployment.environment") == "production"


# ---------------------------------------------------------------------------
# Settings integration tests
# ---------------------------------------------------------------------------


class TestTelemetrySettings:
    """Tests for telemetry-related fields in Settings."""

    def test_defaults(self, monkeypatch) -> None:
        """Telemetry settings have sensible defaults."""
        # Remove test and host env overrides so we see true code defaults.
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        monkeypatch.delenv("OTEL_SERVICE_NAME", raising=False)
        monkeypatch.delenv("OTEL_SERVICE_VERSION", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)

        from main.config.settings import Settings

        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.enable_telemetry is False
        assert s.otel_service_name == "property-agent"
        assert s.otel_service_version == "0.1.0"
        assert s.otel_exporter_otlp_endpoint == "http://localhost:4318"

    def test_env_override(self, monkeypatch) -> None:
        """Telemetry settings can be overridden via environment variables."""
        monkeypatch.setenv("ENABLE_TELEMETRY", "true")
        monkeypatch.setenv("OTEL_SERVICE_NAME", "my-app")
        monkeypatch.setenv("OTEL_SERVICE_VERSION", "2.0.0")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel:4317")

        from main.config.settings import Settings

        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.enable_telemetry is True
        assert s.otel_service_name == "my-app"
        assert s.otel_service_version == "2.0.0"
        assert s.otel_exporter_otlp_endpoint == "http://otel:4317"

    def test_env_override_disable(self, monkeypatch) -> None:
        """Telemetry can be disabled via ENABLE_TELEMETRY=false."""
        monkeypatch.setenv("ENABLE_TELEMETRY", "false")

        from main.config.settings import Settings

        s = Settings(_env_file=None)  # type: ignore[call-arg]
        assert s.enable_telemetry is False
