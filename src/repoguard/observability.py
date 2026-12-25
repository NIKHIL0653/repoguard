"""Structured JSON logging for observability across all repoguard layers."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "latency_ms": getattr(record, "latency_ms", None),
            "error_code": getattr(record, "error_code", None),
        }
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload.update(extra_data)
        return json.dumps(payload, default=str)


def get_logger(name: str = "repoguard") -> logging.Logger:
    """Return a logger configured with structured JSON stdout output."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def log_event(
    logger: logging.Logger,
    message: str,
    *,
    request_id: str,
    latency_ms: float | None = None,
    error_code: str | None = None,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit a structured JSON log entry with standard observability fields."""
    logger.log(
        level,
        message,
        extra={
            "request_id": request_id,
            "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
            "error_code": error_code,
            "extra_data": fields,
        },
    )
