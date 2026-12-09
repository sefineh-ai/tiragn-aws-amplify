"""Amazon EventBridge Scheduler: one one-time schedule per case timer.

- escalation-<case_id>: created when a case is queued, deleted when it is claimed (FR-SHF-04).
- claim-<claim_id>: created on claim, deleted on release, draft save or sign (FR-CLM-04).

Each schedule fires at the exact minute and invokes the timer Lambda, which re-checks the
database before acting, so a late or duplicate firing is harmless. Schedules delete
themselves after running. Locally (scheduler_backend = "none") the same handler is driven by
a sweep over the database (jobs.timers.sweep).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

from app.config import get_settings

log = logging.getLogger("tiragn.scheduler")


@lru_cache
def _client():  # noqa: ANN202
    return boto3.client("scheduler", region_name=get_settings().aws_region)


def _name(kind: str, ref: str) -> str:
    return f"{kind}-{ref}"[:64]


def create(kind: str, ref: str, at: datetime, payload: dict[str, str]) -> None:
    s = get_settings()
    if s.scheduler_backend != "eventbridge":
        return
    at_utc = at.astimezone(UTC).replace(microsecond=0, tzinfo=None)
    try:
        _client().create_schedule(
            Name=_name(kind, ref),
            GroupName=s.scheduler_group,
            ScheduleExpression=f"at({at_utc.isoformat()})",
            ScheduleExpressionTimezone="UTC",
            FlexibleTimeWindow={"Mode": "OFF"},
            ActionAfterCompletion="DELETE",
            Target={
                "Arn": s.scheduler_target_arn,
                "RoleArn": s.scheduler_role_arn,
                "Input": json.dumps({"timer": kind, **payload}),
                "RetryPolicy": {"MaximumRetryAttempts": 3, "MaximumEventAgeInSeconds": 3600},
            },
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConflictException":
            raise


def delete(kind: str, ref: str) -> None:
    s = get_settings()
    if s.scheduler_backend != "eventbridge":
        return
    try:
        _client().delete_schedule(Name=_name(kind, ref), GroupName=s.scheduler_group)
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceNotFoundException":
            log.warning("schedule delete failed", extra={"schedule": _name(kind, ref)})
