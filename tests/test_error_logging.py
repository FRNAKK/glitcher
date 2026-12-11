"""Logging setup + excepthook actually write to the log file."""

from __future__ import annotations

import logging
import sys

import ui.error_logging as error_logging


def test_setup_logging_writes_to_log_file(tmp_path, monkeypatch):
    log_file = tmp_path / "glitcher.log"
    monkeypatch.setattr(error_logging, "LOG_DIR", tmp_path)
    monkeypatch.setattr(error_logging, "LOG_FILE", log_file)

    error_logging.logger.handlers.clear()
    error_logging.setup_logging()
    error_logging.logger.error("test message")
    for handler in error_logging.logger.handlers:
        handler.flush()

    assert log_file.exists()
    assert "test message" in log_file.read_text(encoding="utf-8")
    error_logging.logger.handlers.clear()


def test_install_excepthook_logs_and_calls_original(monkeypatch):
    logged = []
    monkeypatch.setattr(
        error_logging.logger, "critical", lambda msg, exc_info=None: logged.append((msg, exc_info))
    )
    called = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: called.append(a))

    error_logging.install_excepthook()

    try:
        raise ValueError("boom")
    except ValueError:
        exc_info = sys.exc_info()

    sys.excepthook(*exc_info)

    assert logged and logged[0][1] == exc_info
    assert called and called[0] == exc_info
