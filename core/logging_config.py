"""Structured logging configuration for MEERANVI AI."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


class UILogHandler(logging.Handler):
    """Forwards formatted log records to registered UI/observer callbacks."""

    def __init__(self) -> None:
        super().__init__()
        self._callbacks: list[Callable[[str, str], None]] = []

    def add_callback(self, cb: Callable[[str, str], None]) -> None:
        if cb not in self._callbacks:
            self._callbacks.append(cb)

    def remove_callback(self, cb: Callable[[str, str], None]) -> None:
        if cb in self._callbacks:
            self._callbacks.remove(cb)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            level = record.levelname
            for cb in list(self._callbacks):
                cb(level, msg)
        except Exception:
            self.handleError(record)


ui_log_handler = UILogHandler()
ui_log_handler.setFormatter(
    logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s", "%H:%M:%S")
)


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Initialize root and Meeranvi loggers with rotating file + console + UI stream."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger("meeranvi")
    if root.handlers:
        return root

    root.setLevel(level)
    root.propagate = False

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        LOG_DIR / "meeranvi.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.setLevel(level)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)
    console_handler.setLevel(level)

    ui_log_handler.setLevel(level)

    root.addHandler(file_handler)
    root.addHandler(console_handler)
    root.addHandler(ui_log_handler)

    # Dedicated audit logger (never propagated to root to keep security trail clean)
    audit_logger = logging.getLogger("meeranvi.audit")
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False
    if not audit_logger.handlers:
        audit_handler = RotatingFileHandler(
            LOG_DIR / "audit.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        audit_handler.setFormatter(fmt)
        audit_logger.addHandler(audit_handler)
        audit_logger.addHandler(ui_log_handler)

    return root
