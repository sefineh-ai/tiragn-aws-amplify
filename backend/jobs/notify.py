"""Notification delivery worker (FR-NTF-01, FR-NTF-03, FR-NTF-05). Idempotent per row."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from app.db import session_scope
from app.services import notify
from jobs.common import sqs_batch

log = logging.getLogger("tiragn.notify")


def process(body: dict[str, Any]) -> None:
    with session_scope() as db:
        row = notify.deliver(db, uuid.UUID(str(body["notification_id"])))
        failed = row is not None and row.status == "failed"
    # Commit the failure first (FR-NTF-05), then raise so SQS retries; after maxReceiveCount
    # the message goes to the dead-letter queue, which is alarmed.
    if failed:
        raise RuntimeError(f"delivery failed for notification {body['notification_id']}")


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    return sqs_batch(event, process)
