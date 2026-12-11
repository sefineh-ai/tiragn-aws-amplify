"""Operator commands, run by hand with `aws lambda invoke` on the Ingest function (no public route).

- `{"ops": "list_admins"}`: the administrator accounts, without any secret.
- `{"ops": "create_admin", "email": ..., "name": ..., "password": optional}`: a new administrator
  with the given password, or a generated one. The password is returned once in the invoke response and never logged; the person
  sets up two-factor sign-in at their first sign-in (FR-AUTH-05).
- `{"ops": "notification_stats"}`: notification counts of the last 14 days by type, channel and status.
- `{"ops": "tour_pdfs"}`: redraw the signed PDFs of the judge-tour reports with the current layout.
- `{"ops": "sign_reports"}`: add the AWS KMS signature to signed reports and addenda made before
  report signatures existed (each fingerprint is checked first; nothing else changes).
- `{"ops": "tour_text"}`: bring the history and question of existing judge-tour cases up to
  `tour_data.py` and make their translations (the 2 a.m. referral is written in Amharic).
- `{"ops": "images_status"}`: read-only; the cases whose images the image store no longer has.
- `{"ops": "restore_images", "case_number": ...}`: re-import one case's images from their source
  (TCIA for tour cases, the S3 upload otherwise) with the same UIDs (app/services/images.py).
- `{"ops": "demo_accounts", "password": ...}`: create or restore the shared demo accounts
  (administrator, radiologist, referring physician) with this password (`app/services/demo.py`).
- `{"ops": "test_accounts", "password": ...}`: the same for the end-to-end test's own radiologist
  and physician (`demo.TEST_ACCOUNTS`); refused in production.
- `{"ops": "video_accounts", "password": ..., "phone": optional}`: the demo video's story accounts
  (`demo.VIDEO_ACCOUNTS`), with the physician's phone for the text-message scene; refused in production.
"""

from __future__ import annotations

import secrets
import string
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit
from app.models import Addendum, Case, Notification, Report, User
from app.services import queue, reports, signin_admin, signing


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
    if op == "sign_reports":
        return sign_reports(db)
    if op == "tour_text":
        from app.services import tour

        return tour.refresh_text(db)
    if op == "images_status":
        from app.services import images

        return images.status(db)
    if op == "restore_images":
        from app.services import images

        return images.restore(db, str(event.get("case_number") or ""))
    if op == "demo_accounts":
        from app.services import demo

        return demo.ensure(db, str(event.get("password") or ""))
    if op == "test_accounts":
        from app.services import demo

        return demo.ensure_test_accounts(db, str(event.get("password") or ""))
    if op == "video_accounts":
        from app.services import demo

        return demo.ensure_video_accounts(db, str(event.get("password") or ""), event.get("phone") or None)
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


def sign_reports(db: Session) -> dict[str, Any]:
    """FR-SEC-12: sign the fingerprints of reports and addenda signed before KMS signatures existed.
    A fingerprint that no longer matches its content is never signed; it is counted instead."""
    if not signing.key_id():
        return {"error": "no report signing key is configured"}
    signed = mismatched = 0
    for r in db.scalars(select(Report).where(Report.status == "signed", Report.kms_signature.is_(None))):
        if not reports.verify(r):
            mismatched += 1
            continue
        r.kms_signature, r.kms_key_id = signing.sign_digest(r.content_sha256 or "")
        signed += 1
    for a in db.scalars(select(Addendum).where(Addendum.kms_signature.is_(None))):
        if not reports.verify_addendum(a):
            mismatched += 1
            continue
        a.kms_signature, a.kms_key_id = signing.sign_digest(a.content_sha256)
        signed += 1
    audit.record(db, None, "reports.kms_signed", details={"signed": signed, "mismatched": mismatched})
    return {"signed": signed, "mismatched": mismatched}
