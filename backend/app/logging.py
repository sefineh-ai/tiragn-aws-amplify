"""Structured JSON logs (NFR-14) that never carry patient identifiers (FR-SEC-11).

Log case IDs only. Any `extra` key named like a patient identifier is dropped.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from datetime import UTC, datetime

_FORBIDDEN = {"patient_name", "patient_dob", "name", "full_name", "email", "phone", "password", "token"}
_STD = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in _STD or key.startswith("_"):
                continue
            out[key] = "[redacted]" if key in _FORBIDDEN else value
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
    root.setLevel(level)
    logging.getLogger("botocore").setLevel("WARNING")
    logging.getLogger("httpx").setLevel("WARNING")


log = logging.getLogger("tiragn")


def metric(name: str, value: float, unit: str = "None", **dimensions: str) -> None:
    """Publish one CloudWatch metric in the Tiragn namespace through the embedded metric format:
    a JSON line on stdout that CloudWatch Logs turns into a metric, with no API call. Dimensions
    are never patient data. Each dimension value adds a metric (the free tier covers ten)."""
    line = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": "Tiragn",
                    "Dimensions": [sorted(dimensions)],
                    "Metrics": [{"Name": name, "Unit": unit}],
                }
            ],
        },
        **dimensions,
        name: value,
    }
    print(json.dumps(line), flush=True)
