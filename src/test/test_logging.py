"""Tests for the structured logging configuration module."""

from __future__ import annotations

import ast
import json
import logging
from collections.abc import Iterator
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import structlog

import main.config.logging as logging_config
from main.config.logging import (
    _add_correlation_id,
    _add_log_level_upper,
    get_logger,
    reset_logging_state,
    setup_logging,
)


@pytest.fixture(autouse=True, scope="module")
def _restore_global_logging_state() -> Iterator[None]:
    """Keep logging tests from changing configuration used by cached loggers."""
    structlog_config = structlog.get_config()
    was_structlog_configured = structlog.is_configured()
    root = logging.getLogger()
    root_handlers = list(root.handlers)
    root_level = root.level
    was_logging_configured = logging_config._configured
    noisy_logger_levels = {
        name: logging.getLogger(name).level
        for name in ("httpx", "httpcore", "uvicorn.access", "opentelemetry")
    }

    yield

    if was_structlog_configured:
        structlog.configure(
            processors=structlog_config["processors"],
            context_class=structlog_config["context_class"],
            wrapper_class=structlog_config["wrapper_class"],
            logger_factory=structlog_config["logger_factory"],
            cache_logger_on_first_use=structlog_config["cache_logger_on_first_use"],
        )
    else:
        structlog.reset_defaults()
    root.handlers[:] = root_handlers
    root.setLevel(root_level)
    logging_config._configured = was_logging_configured
    for name, level in noisy_logger_levels.items():
        logging.getLogger(name).setLevel(level)


def _capture_stream(stream: StringIO) -> None:
    """Replace the root logger's handler stream with a StringIO for capture."""
    root = logging.getLogger()
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.stream = stream


class TestSetupLogging:
    """Tests for setup_logging()."""

    def setup_method(self) -> None:
        """Reset logging state before each test."""
        reset_logging_state()
        # Reset structlog configuration to avoid interference between tests.
        structlog.reset_defaults()

    def teardown_method(self) -> None:
        """Clean up after each test."""
        reset_logging_state()
        structlog.reset_defaults()

    def test_setup_logging_is_idempotent(self) -> None:
        """Calling setup_logging() twice should not raise or reconfigure."""
        setup_logging(log_level="INFO", json_output=False)
        setup_logging(log_level="DEBUG", json_output=False)  # second call should be a no-op

        # The log level should remain INFO from the first call
        root = logging.getLogger()
        assert root.level == logging.INFO

    def test_setup_logging_sets_root_level(self) -> None:
        """setup_logging should configure the root logger level."""
        setup_logging(log_level="WARNING", json_output=False)
        root = logging.getLogger()
        assert root.level == logging.WARNING

    def test_setup_logging_json_output_auto_production(self) -> None:
        """JSON output should be auto-selected for production environment."""
        reset_logging_state()
        setup_logging(log_level="INFO", environment="production")
        # Verify structlog is configured (no crash)
        log = get_logger("test")
        log.info("test_event")

    def test_setup_logging_json_output_auto_development(self) -> None:
        """Console output should be auto-selected for development environment."""
        reset_logging_state()
        setup_logging(log_level="INFO", environment="development")
        log = get_logger("test")
        log.info("test_event")

    def test_setup_logging_explicit_json_output(self) -> None:
        """Explicit json_output=True should override environment auto-detection."""
        reset_logging_state()
        setup_logging(log_level="INFO", json_output=True, environment="development")
        log = get_logger("test")
        log.info("test_event")

    def test_setup_logging_quietens_noisy_loggers(self) -> None:
        """Noisy third-party loggers should be set to WARNING."""
        setup_logging(log_level="INFO", json_output=False)
        assert logging.getLogger("httpx").level == logging.WARNING
        assert logging.getLogger("httpcore").level == logging.WARNING
        assert logging.getLogger("uvicorn.access").level == logging.WARNING
        assert logging.getLogger("opentelemetry").level == logging.WARNING

    def test_setup_logging_json_format_produces_valid_json(self) -> None:
        """With json_output=True, log events should produce valid JSON lines."""
        reset_logging_state()
        stream = StringIO()
        setup_logging(json_output=True, log_level="DEBUG")
        _capture_stream(stream)

        log = get_logger("test.json")
        log.info("hello_json", count=42)

        output = stream.getvalue().strip()
        assert output, "Expected some log output"
        # The last line should be valid JSON
        last_line = output.split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["event"] == "hello_json"
        assert parsed["count"] == 42
        assert "timestamp" in parsed

    def test_setup_logging_filters_below_root_level(self) -> None:
        """Structlog events below the configured root level should be suppressed."""
        reset_logging_state()
        stream = StringIO()
        setup_logging(log_level="INFO", json_output=False)
        _capture_stream(stream)

        log = get_logger("test.filter")
        log.debug("hidden_debug")
        log.info("visible_info")

        output = stream.getvalue()
        assert "visible_info" in output
        assert "hidden_debug" not in output

    def test_setup_logging_filters_preconfigured_loggers(self) -> None:
        """Loggers created before setup should still respect the configured level."""
        reset_logging_state()
        stream = StringIO()
        log = get_logger("test.preconfigured")

        setup_logging(log_level="INFO", json_output=False)
        _capture_stream(stream)

        log.debug("hidden_preconfigured_debug")
        log.info("visible_preconfigured_info")

        output = stream.getvalue()
        assert "visible_preconfigured_info" in output
        assert "hidden_preconfigured_debug" not in output

    def test_setup_logging_configures_prebound_loggers(self) -> None:
        """Initial bindings must not freeze the logger backend before setup."""
        reset_logging_state()
        stream = StringIO()
        log = get_logger("test.prebound", component="capture-boundary")

        setup_logging(json_output=True, log_level="INFO")
        _capture_stream(stream)
        log.info("visible_prebound_info")

        output = stream.getvalue().strip()
        assert output, "Expected the pre-bound logger to use configured stdlib logging"
        parsed = json.loads(output.split("\n")[-1])
        assert parsed["event"] == "visible_prebound_info"
        assert parsed["component"] == "capture-boundary"

    def test_console_exceptions_do_not_render_locals(self) -> None:
        """Console tracebacks must not expose local variables."""
        reset_logging_state()
        stream = StringIO()
        setup_logging(json_output=False, log_level="DEBUG")
        _capture_stream(stream)

        log = get_logger("test.console")
        local_secret = "secret-value-that-must-not-be-rendered"

        try:
            raise RuntimeError("boom")
        except RuntimeError:
            log.exception("console_exception")

        output = stream.getvalue()
        assert "console_exception" in output
        assert local_secret not in output
        assert "local_secret" not in output

    @pytest.mark.parametrize(
        ("environment", "log_level", "expect_json"),
        [
            ("development", "WARNING", False),
            ("staging", "DEBUG", True),
            ("production", "ERROR", True),
        ],
    )
    def test_setup_logging_loads_defaults_from_settings(
        self,
        environment: str,
        log_level: str,
        expect_json: bool,
    ) -> None:
        """Omitted log_level and environment fall back to get_settings()."""
        fake_settings = SimpleNamespace(log_level=log_level, environment=environment)
        stream = StringIO()
        with patch("main.config.settings.get_settings", return_value=fake_settings) as mock_get:
            setup_logging()
        mock_get.assert_called_once_with()

        root = logging.getLogger()
        assert root.level == getattr(logging, log_level)

        _capture_stream(stream)
        log = get_logger("test.settings.defaults")
        getattr(log, log_level.lower())("settings_default_event", env=environment)

        output = stream.getvalue().strip()
        assert output, "Expected rendered output at configured settings level"
        last_line = output.split("\n")[-1]
        if expect_json:
            parsed = json.loads(last_line)
            assert parsed["event"] == "settings_default_event"
            assert parsed["level"] == log_level
            assert parsed["env"] == environment
        else:
            with pytest.raises(json.JSONDecodeError):
                json.loads(last_line)
            assert "settings_default_event" in output

    def test_setup_logging_explicit_args_skip_get_settings(self) -> None:
        """Providing both log_level and environment skips loading Settings."""
        with patch("main.config.settings.get_settings") as mock_get:
            setup_logging(log_level="WARNING", environment="staging")
        mock_get.assert_not_called()
        assert logging.getLogger().level == logging.WARNING

    def test_setup_logging_explicit_log_level_and_json_output_skips_get_settings(self) -> None:
        """Providing both log_level and json_output skips loading Settings."""
        stream = StringIO()
        with patch("main.config.settings.get_settings") as mock_get:
            setup_logging(log_level="DEBUG", json_output=True)
        mock_get.assert_not_called()
        assert logging.getLogger().level == logging.DEBUG
        _capture_stream(stream)
        get_logger("test.explicit.json").debug("explicit_json_event")
        parsed = json.loads(stream.getvalue().strip().split("\n")[-1])
        assert parsed["event"] == "explicit_json_event"
        assert parsed["level"] == "DEBUG"

    def test_setup_logging_failed_settings_load_does_not_poison_retry(self) -> None:
        """A failed get_settings() leaves logging unconfigured so a retry succeeds."""
        with (
            patch(
                "main.config.settings.get_settings",
                side_effect=ValueError("Production environment requires OPENAI_API_KEY"),
            ),
            pytest.raises(ValueError, match="OPENAI_API_KEY"),
        ):
            setup_logging()

        assert logging_config._configured is False

        stream = StringIO()
        fake_settings = SimpleNamespace(log_level="DEBUG", environment="staging")
        with patch("main.config.settings.get_settings", return_value=fake_settings):
            setup_logging()

        assert logging_config._configured is True
        assert logging.getLogger().level == logging.DEBUG
        _capture_stream(stream)
        get_logger("test.retry").debug("retry_succeeded")
        parsed = json.loads(stream.getvalue().strip().split("\n")[-1])
        assert parsed["event"] == "retry_succeeded"
        assert parsed["level"] == "DEBUG"

    def test_structlog_printf_arguments_interpolate_without_positional_args_key(self) -> None:
        """Legacy printf-style structlog calls interpolate cleanly without leaking keys."""
        stream = StringIO()
        setup_logging(log_level="DEBUG", json_output=True, environment="production")
        _capture_stream(stream)

        log = get_logger("test.printf")
        log.info("value=%s count=%d", "alpha", 3)

        last_line = stream.getvalue().strip().split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["event"] == "value=alpha count=3"
        assert "positional_args" not in parsed

    def test_no_logging_basic_config_in_src_main(self) -> None:
        """No module under src/main/ may call logging.basicConfig()."""
        src_main = Path(__file__).resolve().parents[1] / "main"
        offenders: list[str] = []
        for py_file in sorted(src_main.rglob("*.py")):
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    func = node.func
                    is_attr_basic = (
                        isinstance(func, ast.Attribute) and func.attr == "basicConfig"
                    )
                    is_name_basic = (
                        isinstance(func, ast.Name) and func.id == "basicConfig"
                    )
                    if is_attr_basic or is_name_basic:
                        rel = py_file.relative_to(src_main.parent.parent).as_posix()
                        offenders.append(f"{rel}:{node.lineno}")
        assert offenders == []


class TestGetLogger:
    """Tests for get_logger()."""

    def setup_method(self) -> None:
        reset_logging_state()
        structlog.reset_defaults()
        setup_logging(log_level="DEBUG", json_output=True)

    def teardown_method(self) -> None:
        reset_logging_state()
        structlog.reset_defaults()

    def test_get_logger_returns_bound_logger(self) -> None:
        """get_logger() should return a structlog BoundLogger."""
        log = get_logger("test.module")
        assert log is not None
        # Should have standard logging methods
        assert callable(getattr(log, "info", None))
        assert callable(getattr(log, "warning", None))
        assert callable(getattr(log, "error", None))

    def test_get_logger_with_initial_bindings(self) -> None:
        """get_logger() should support initial context bindings."""
        stream = StringIO()
        _capture_stream(stream)

        log = get_logger("test.bindings", portal="PropertyGuru", agent="collector")
        log.info("test_event")

        output = stream.getvalue().strip()
        last_line = output.split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["portal"] == "PropertyGuru"
        assert parsed["agent"] == "collector"

    def test_get_logger_bind_creates_child(self) -> None:
        """Calling .bind() on a logger should return a new logger with added context."""
        stream = StringIO()
        _capture_stream(stream)

        log = get_logger("test.bind")
        child = log.bind(run_id="abc-123")
        child.info("with_run_id")

        output = stream.getvalue().strip()
        last_line = output.split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["run_id"] == "abc-123"

    def test_get_logger_without_name(self) -> None:
        """get_logger() without a name should still work."""
        log = get_logger()
        assert log is not None


class TestProcessors:
    """Tests for custom structlog processors."""

    def test_add_log_level_upper(self) -> None:
        """_add_log_level_upper should uppercase the level key."""
        event = {"level": "info", "event": "test"}
        result = _add_log_level_upper(None, "info", event)
        assert result["level"] == "INFO"

    def test_add_log_level_upper_missing(self) -> None:
        """_add_log_level_upper should be a no-op when level is absent."""
        event = {"event": "test"}
        result = _add_log_level_upper(None, "info", event)
        assert "level" not in result

    def test_add_correlation_id_from_context(self) -> None:
        """_add_correlation_id should inject cid from telemetry context."""
        with patch(
            "main.telemetry.context.get_correlation_id",
            return_value="test-cid-123",
        ):
            event: dict = {"event": "test"}
            result = _add_correlation_id(None, "info", event)
            assert result["correlation_id"] == "test-cid-123"

    def test_add_correlation_id_already_present(self) -> None:
        """If correlation_id is already in event_dict, it should not be overwritten."""
        event: dict = {"event": "test", "correlation_id": "existing-cid"}
        result = _add_correlation_id(None, "info", event)
        assert result["correlation_id"] == "existing-cid"

    def test_add_correlation_id_none(self) -> None:
        """If no correlation ID is set, the key should not appear."""
        with patch(
            "main.telemetry.context.get_correlation_id",
            return_value=None,
        ):
            event: dict = {"event": "test"}
            result = _add_correlation_id(None, "info", event)
            assert "correlation_id" not in result


class TestResetLoggingState:
    """Tests for reset_logging_state()."""

    def test_reset_allows_reconfiguration(self) -> None:
        """After reset, setup_logging should configure again."""
        setup_logging(log_level="INFO", json_output=False)
        root = logging.getLogger()
        assert root.level == logging.INFO

        reset_logging_state()
        structlog.reset_defaults()

        setup_logging(log_level="DEBUG", json_output=False)
        root = logging.getLogger()
        assert root.level == logging.DEBUG

        # Cleanup
        reset_logging_state()
        structlog.reset_defaults()


class TestStdlibIntegration:
    """Tests that stdlib loggers route through structlog."""

    def setup_method(self) -> None:
        reset_logging_state()
        structlog.reset_defaults()

    def teardown_method(self) -> None:
        reset_logging_state()
        structlog.reset_defaults()

    def test_stdlib_logger_produces_structured_output(self) -> None:
        """A standard logging.getLogger() call should produce structured output."""
        stream = StringIO()
        setup_logging(json_output=True, log_level="DEBUG")
        _capture_stream(stream)

        stdlib_logger = logging.getLogger("test.stdlib")
        stdlib_logger.info("hello from stdlib")

        output = stream.getvalue().strip()
        assert output, "Expected log output from stdlib logger"
        last_line = output.split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["event"] == "hello from stdlib"

    def test_stdlib_printf_arguments_interpolate_without_positional_args_key(self) -> None:
        """Stdlib printf-style formatting still interpolates cleanly without leaking keys."""
        stream = StringIO()
        setup_logging(json_output=True, log_level="DEBUG", environment="production")
        _capture_stream(stream)

        stdlib_logger = logging.getLogger("test.stdlib.printf")
        stdlib_logger.info("std=%s num=%d", "beta", 7)

        last_line = stream.getvalue().strip().split("\n")[-1]
        parsed = json.loads(last_line)
        assert parsed["event"] == "std=beta num=7"
        assert "positional_args" not in parsed
