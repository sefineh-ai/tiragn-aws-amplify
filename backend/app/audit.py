"""Append-only audit trail (FR-AUD-01, FR-AUD-02). The database refuses UPDATE, DELETE and
TRUNCATE on audit_logs for everyone, the table owner included."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    actor_id: uuid.UUID | None,
    action: str,
    *,
    case_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            case_id=case_id,
            target_type=target_type,
            target_id=target_id,
            ip_address=ip,
            user_agent=(user_agent or "")[:512] or None,
            details=details or {},
        )
    )
    db.flush()
