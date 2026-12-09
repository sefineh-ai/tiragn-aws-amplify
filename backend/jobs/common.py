"""Shared SQS handler plumbing: JSON logs, one transaction per message, partial batch failure
reporting (so one bad message goes to the dead-letter queue without failing the batch)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from app.logging import configure_logging

configure_logging()
log = logging.getLogger("tiragn.jobs")


def sqs_batch(event: dict[str, Any], handle: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    failures = []
    for record in event.get("Records", []):
        mid = record.get("messageId", "")
        try:
            body = json.loads(record.get("body") or "{}")
            if not isinstance(body, dict):
                raise ValueError("message body is not an object")
            # How many times SQS has delivered this message, so a worker can give up cleanly
            # on its last try instead of leaving work half done in the dead-letter queue.
            body["_attempt"] = int((record.get("attributes") or {}).get("ApproximateReceiveCount", "1"))
            handle(body)
        except Exception:  # noqa: BLE001 - reported to SQS, retried, then dead-lettered
            log.exception("message failed", extra={"message_id": mid})
            failures.append({"itemIdentifier": mid})
    return {"batchItemFailures": failures}
