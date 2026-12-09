"""Operator commands, run by hand with `aws lambda invoke` on the Ingest function (no public route).

- `{"ops": "list_admins"}`: the administrator accounts, without any secret.
- `{"ops": "create_admin", "email": ..., "name": ..., "password": optional}`: a new administrator
  with the given password, or a generated one. The password is returned once in the invoke response and never logged; the person
  sets up two-factor sign-in at their first sign-in (FR-AUTH-05).
- `{"ops": "notification_stats"}`: notification counts of the last 14 days by type, channel and status.
- `{"ops": "tour_pdfs"}`: redraw the signed PDFs of the judge-tour reports with the current layout.
- `{"ops": "demo_accounts", "password": ...}`: create or restore the shared demo accounts
  (administrator, radiologist, referring physician) with this password (`app/services/demo.py`).
"""

from __future__ import annotations

import secrets
import string
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.models import Case, Notification, Report, User
from app.services import queue, signin_admin


def list_admins(db: Session) -> dict[str, Any]:
    rows = db.scalars(select(User).where(User.role == "admin").order_by(User.created_at)).all()
    return {"admins": [{"email": u.email, "name": u.full_name, "status": u.status} for u in rows]}


def _password() -> str:
    # 20 random characters plus one of each class, so any reasonable password policy accepts it.
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(20))
    return core + secrets.choice(string.ascii_uppercase) + secrets.choice(string.digits) + "!"


def create_admin(
    db: Session, email: str, name: str, password: str | None = None, tz: str = "Africa/Addis_Ababa"
) -> dict[str, Any]:
    email = email.strip().lower()
    if not email or "@" not in email or not name.strip():
        return {"error": "email and name are required"}
    if db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
        return {"error": "a Tiragn user with this email already exists"}
    if signin_admin.find_user(email) is not None:
        return {"error": "a sign-in account with this email already exists"}
    if password is not None and len(password) < 12:  # FR-SEC-15, as amplify.jsonc minPasswordLength
        return {"error": "the password must have at least 12 characters"}
    password = password or _password()
    sub = signin_admin.create_user(email, password, name.strip())
    user = User(
        auth_user_id=sub, email=email, full_name=name.strip(), role="admin", status="active", timezone=tz
    )
    db.add(user)
    db.flush()
    audit.record(db, None, "admin.bootstrapped", target_type="user", target_id=str(user.id))
    return {"email": email, "password": password, "user_id": str(user.id)}


def run(db: Session, event: dict[str, Any]) -> dict[str, Any]:
    op = event.get("ops")
    if op == "list_admins":
        return list_admins(db)
    if op == "create_admin":
        pw = event.get("password")
        return create_admin(
            db, str(event.get("email", "")), str(event.get("name", "")), str(pw) if pw else None
        )
    if op == "notification_stats":
        return notification_stats(db)
    if op == "tour_pdfs":
        return tour_pdfs(db)
    if op == "demo_accounts":
        from app.services import demo

        return demo.ensure(db, str(event.get("password") or ""))
    return {"error": f"unknown operator command: {op}"}


def notification_stats(db: Session) -> dict[str, Any]:
    """Read-only: notification rows of the last 14 days by type, channel and status, with the
    latest error per group (no names, emails or message text)."""
    rows = db.execute(
        select(
            Notification.type,
            Notification.channel,
            Notification.status,
            func.count(),
            func.max(Notification.created_at),
            func.max(Notification.error),
        )
        .where(Notification.created_at > func.now() - func.make_interval(0, 0, 0, 14))
        .group_by(Notification.type, Notification.channel, Notification.status)
        .order_by(Notification.type)
    ).all()
    return {
        "groups": [
            {
                "type": t,
                "channel": c,
                "status": s,
                "count": n,
                "latest": str(last),
                "error": (err or "")[:200],
            }
            for t, c, s, n, last, err in rows
        ]
    }


def tour_pdfs(db: Session) -> dict[str, Any]:
    """Queue a redraw of every signed judge-tour report PDF (real reports are never touched)."""
    from app.services import tour

    reapproved = tour.reapprove_radiologists(db)
    ids = db.scalars(
        select(Report.id)
        .join(Case, Case.id == Report.case_id)
        .where(Case.tour_key.is_not(None), Report.status == "signed")
    ).all()
    for rid in ids:
        queue.enqueue_pdf(db, "report", str(rid), redraw=True)
    return {"queued": len(ids), "reapproved": reapproved}
