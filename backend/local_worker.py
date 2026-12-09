"""Local stand-in for the SQS-triggered Lambdas and EventBridge Scheduler.

Polls the ElasticMQ queues and calls the same handlers the Lambdas run, with the same event
shape; every 30 seconds it runs the timer sweep (claim expiry, escalation). Usage:
    uv run --env-file .env python local_worker.py
"""

from __future__ import annotations

import logging
import time

import boto3

from app.config import get_settings
from app.logging import configure_logging
from jobs import ingest, notify, pdf, timers

configure_logging()
log = logging.getLogger("tiragn.local_worker")


def main() -> None:
    s = get_settings()
    sqs = boto3.client("sqs", region_name=s.aws_region, endpoint_url=s.sqs_endpoint_url)
    routes = [
        (s.ingest_queue_url, ingest.handler),
        (s.pdf_queue_url, pdf.handler),
        (s.notify_queue_url, notify.handler),
    ]
    last_sweep = 0.0
    log.info("local worker started")
    while True:
        for url, handler in routes:
            msgs = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=5, WaitTimeSeconds=1).get(
                "Messages", []
            )
            if not msgs:
                continue
            event = {"Records": [{"messageId": m["MessageId"], "body": m["Body"]} for m in msgs]}
            failed = {f["itemIdentifier"] for f in handler(event, None)["batchItemFailures"]}
            for m in msgs:
                if m["MessageId"] not in failed:
                    sqs.delete_message(QueueUrl=url, ReceiptHandle=m["ReceiptHandle"])
        if time.time() - last_sweep > 30:
            timers.handler({"timer": "sweep"}, None)
            last_sweep = time.time()


if __name__ == "__main__":
    main()
