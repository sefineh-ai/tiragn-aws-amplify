"""Amazon SQS (ElasticMQ locally). Every consumer is idempotent and has a dead-letter queue."""

from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

import boto3
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import after_commit

log = logging.getLogger("tiragn.queue")


@lru_cache
def _client(endpoint: str | None):  # noqa: ANN202
    return boto3.client("sqs", region_name=get_settings().aws_region, endpoint_url=endpoint or None)


def send(queue_url: str, message: dict[str, Any]) -> None:
    if not queue_url:
        log.warning("queue not configured; message dropped", extra={"kind": message.get("kind")})
        return
    _client(get_settings().sqs_endpoint_url).send_message(QueueUrl=queue_url, MessageBody=json.dumps(message))


def _later(db: Session | None, queue_url: str, message: dict[str, Any]) -> None:
    """Send after the caller's transaction commits (the worker must see the committed rows)."""
    if db is None:
        send(queue_url, message)
    else:
        after_commit(db, lambda: send(queue_url, message))


def enqueue_ingest(db: Session | None, case_id: str) -> None:
    _later(db, get_settings().ingest_queue_url, {"kind": "ingest", "case_id": case_id})


def enqueue_pdf(
    db: Session | None, kind: str, report_id: str, addendum_id: str | None = None, *, redraw: bool = False
) -> None:
    msg: dict[str, Any] = {"kind": kind, "report_id": report_id, "addendum_id": addendum_id}
    if redraw:
        msg["redraw"] = True  # tour reports only: see jobs/pdf.py
    _later(db, get_settings().pdf_queue_url, msg)


def enqueue_notification(db: Session | None, notification_id: str) -> None:
    _later(db, get_settings().notify_queue_url, {"kind": "notify", "notification_id": notification_id})
