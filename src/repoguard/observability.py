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


class LangfuseTracer:
    """Optional Langfuse trace/score recorder (no-op when keys are unset)."""

    def __init__(
        self,
        *,
        public_key: str | None,
        secret_key: str | None,
        host: str = "https://cloud.langfuse.com",
    ) -> None:
        self._client: Any = None
        if public_key and secret_key:
            from langfuse import Langfuse

            self._client = Langfuse(
                public_key=public_key,
                secret_key=secret_key,
                host=host,
            )

    @property
    def enabled(self) -> bool:
        return self._client is not None

    def record_review(
        self,
        *,
        run_id: str,
        provider: str,
        base_ref: str,
        head_ref: str,
        risk_tier: str,
        accepted_count: int,
        rejected_count: int,
        total_latency_ms: float,
        total_tokens: int,
        estimated_cost_usd: float,
        traces: list[Any],
    ) -> None:
        """Send one complete review trace, child spans, and KPI scores to Langfuse."""
        if not self._client:
            return
        total_candidates = accepted_count + rejected_count
        suppression_rate = (rejected_count / total_candidates) if total_candidates else 0.0
        with self._client.start_as_current_observation(
            as_type="span",
            name="repoguard.review",
            input={"base_ref": base_ref, "head_ref": head_ref, "provider": provider, "run_id": run_id},
            output={
                "risk_tier": risk_tier,
                "accepted": accepted_count,
                "rejected": rejected_count,
            },
            metadata={
                "latency_ms": total_latency_ms,
                "total_tokens": total_tokens,
                "estimated_cost_usd": estimated_cost_usd,
            },
        ):
            for ev in traces:
                span = self._client.start_observation(
                    as_type="tool" if ev.event_type == "tool_call" else "span",
                    name=f"{ev.agent}.{ev.event_type}",
                    input=ev.payload,
                    metadata={"stage": ev.stage, "latency_ms": ev.latency_ms},
                )
                span.end()
            self._client.score_current_trace(name="accepted_findings", value=float(accepted_count))
            self._client.score_current_trace(name="rejected_findings", value=float(rejected_count))
            self._client.score_current_trace(
                name="noise_suppression_rate",
                value=round(suppression_rate, 4),
            )
            self._client.score_current_trace(
                name="estimated_cost_usd",
                value=estimated_cost_usd,
            )
        self._client.flush()
