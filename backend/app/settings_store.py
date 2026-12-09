"""Typed access to the `settings` table (FR-ADM-05). Defaults live in the migration."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import Setting

DEFAULTS: dict[str, Any] = {
    "target_turnaround_minutes": {"emergency": 60, "urgent": 240, "routine": 1440},
    "claim_timeout_minutes": {"emergency": 30, "urgent": 60, "routine": 60},
    "escalation_after_minutes": {"emergency": 10, "urgent": 30},
    "message_thread_open_days": 30,
    "max_case_upload_bytes": 2 * 1024**3,
    "max_daily_upload_bytes_per_user": 1024**3,
    "deidentify_on_ingest": True,
    "facility": {"name": "Tiragn Teleradiology", "address": "Addis Ababa, Ethiopia"},
}

EDITABLE = set(DEFAULTS)


def get(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    return row.value if row is not None else DEFAULTS[key]


def all_settings(db: Session) -> dict[str, Any]:
    return {k: get(db, k) for k in DEFAULTS}


def put(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value
    db.flush()


def minutes_for(db: Session, key: str, priority: str) -> int | None:
    value = get(db, key)
    return int(value[priority]) if priority in value else None
