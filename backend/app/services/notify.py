"""Email (Amazon SES) and SMS (AWS End User Messaging) delivery, plus in-app notifications.

`notify()` decides channels from the user's preferences (FR-NTF-04), writes one
`notifications` row per channel (the delivery log, FR-NTF-05) and queues delivery. The
notification worker sends it and records the provider id or error. Critical results always
go by SMS, whatever the preferences (FR-NTF-03). Message bodies never contain the patient's
name: only the case number and a link (FR-SEC-11).
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from functools import lru_cache

import boto3
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Notification, NotificationPreference, User
from app.services import queue, realtime

log = logging.getLogger("tiragn.notify")

# FR-NTF-04 defaults per notification type.
DEFAULT_CHANNELS: dict[str, list[str]] = {
    "case.status_changed": ["in_app"],
    "case.claimed": ["in_app"],
    "report.ready": ["in_app", "email", "sms"],  # FR-NTF-01
    "report.critical": ["in_app", "sms", "email"],  # FR-NTF-03
    "addendum.ready": ["in_app", "email"],
    "message.created": ["in_app", "email"],
    "queue.emergency": ["in_app"],  # FR-Q-06
    "case.escalated": ["in_app", "sms", "email"],  # FR-SHF-04
    "radiologist.decision": ["in_app", "email"],  # FR-VER-03
    "license.expiring": ["in_app", "email"],  # FR-VER-04
    "case.ingest_failed": ["in_app", "email"],
    "radiologist.pending": ["in_app", "email"],  # FR-ADM-01: documents waiting for review
    "coverage.gap": ["in_app", "email"],  # FR-SHF-06: hours in the coming week with nobody on duty
}
FORCED: dict[str, set[str]] = {"report.critical": {"sms"}}


def channels_for(db: Session, user_id: uuid.UUID, ntype: str) -> list[str]:
    pref = db.get(NotificationPreference, (user_id, ntype))
    chosen = list(pref.channels) if pref else list(DEFAULT_CHANNELS.get(ntype, ["in_app"]))
    return sorted(set(chosen) | FORCED.get(ntype, set()))


def notify(
    db: Session,
    user: User,
    ntype: str,
    title: str,
    body: str,
    *,
    case_id: uuid.UUID | None = None,
    dedupe: str | None = None,
) -> list[Notification]:
    """Record and queue one notification per channel. `dedupe` makes retries harmless."""
    rows: list[Notification] = []
    from app.services import demo, i18n

    title, body = i18n.localize(language_of(user), title, body)  # FR-WEB-10

    for channel in channels_for(db, user.id, ntype):
        if channel == "sms" and not user.phone:
            continue
        if channel != "in_app" and demo.is_demo(user):
            continue  # shared demo accounts have no real inbox or phone
        if channel == "email" and demo.is_sample(user):
            continue  # seeded accounts' addresses have no inbox: sending would only bounce
        key = f"{dedupe}:{user.id}:{channel}" if dedupe else None
        stmt = (
            insert(Notification)
            .values(
                user_id=user.id,
                case_id=case_id,
                channel=channel,
                type=ntype,
                title=title,
                body=body,
                status="sent" if channel == "in_app" else "queued",
                sent_at=datetime.now(UTC) if channel == "in_app" else None,
                idempotency_key=key,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(Notification.id)
        )
        new_id = db.scalar(stmt)
        if new_id is None:
            continue  # already recorded by an earlier attempt
        row = db.get(Notification, new_id)
        assert row is not None
        rows.append(row)
    db.flush()
    for row in rows:
        if row.channel == "in_app":
            realtime.push(
                db,
                [user.id],
                "notification.created",
                {
                    "id": str(row.id),
                    "type": ntype,
                    "title": title,
                    "case_id": str(case_id) if case_id else None,
                },
            )
        else:
            queue.enqueue_notification(db, str(row.id))
    return rows


def notify_admins(db: Session, ntype: str, title: str, body: str, *, dedupe: str | None = None) -> int:
    """Notify every active administrator; returns how many were notified."""
    admins = db.scalars(select(User).where(User.role == "admin", User.status == "active")).all()
    for admin in admins:
        notify(db, admin, ntype, title, body, dedupe=dedupe)
    return len(admins)


# --------------------------------------------------------------------------- delivery


@lru_cache
def _ses():  # noqa: ANN202
    return boto3.client("sesv2", region_name=get_settings().aws_region)


@lru_cache
def _sms():  # noqa: ANN202
    return boto3.client("pinpoint-sms-voice-v2", region_name=get_settings().aws_region)


def language_of(user: User) -> str:
    """FR-WEB-10: patients and referring physicians may choose Amharic; our radiologists and the
    administrators work in English, whatever their browser's language."""
    return user.language if user.role in ("patient", "physician") else "en"


def link_for(row: Notification) -> str:
    """FR-NTF-01: a link straight to the case. It opens only after sign-in and the access
    check; the report itself is then issued as a 15-minute link (FR-NTF-02)."""
    base = get_settings().frontend_url.rstrip("/")
    return f"{base}/cases/{row.case_id}" if row.case_id else base


_ETHIOPIC = re.compile("[\u1200-\u139f\u2d80-\u2ddf\uab00-\uab2f]")


def sms_parts(text: str) -> int:
    """How many parts a carrier bills for `text`. Text outside plain ASCII, Amharic included,
    goes as UCS-2: 70 characters in one part, 67 per part once split (160 and 153 otherwise)."""
    single, per_part = (70, 67) if any(ord(ch) > 127 for ch in text) else (160, 153)
    return 1 if len(text) <= single else -(-len(text) // per_part)


def sms_text(row: Notification) -> str:
    """FR-NTF-01: the title and a link to the case. The body joins them only while the message
    fits in two parts: each part is billed at the destination's rate, and with the body an
    Amharic text needs three. Amharic ends its sentence with the Ethiopic full stop."""
    stop = "።" if _ETHIOPIC.search(row.title) else "."
    link = link_for(row)
    full = f"{row.title}{stop} {row.body} {link}"
    return full if sms_parts(full) <= 2 else f"{row.title}{stop} {link}"


def _email_html(title: str, body: str, link: str, language: str = "en") -> str:
    from html import escape

    from app.services.i18n import word

    label = word(language, "Open the case" if "/cases/" in link else "Open Tiragn")
    footer = word(language, "Tiragn teleradiology. Do not reply to this email.")
    return (
        f"<div style='font-family:system-ui,sans-serif;max-width:560px'>"
        f"<h2 style='color:#025672'>{escape(title)}</h2><p>{escape(body)}</p>"
        f"<p><a href='{escape(link)}' style='color:#025672'>{escape(label)}</a></p>"
        f"<p style='color:#666;font-size:12px'>{escape(footer)}</p></div>"
    )


def deliver(db: Session, notification_id: uuid.UUID) -> Notification | None:
    """Send one queued email/SMS. Idempotent: a row already sent is left alone."""
    row = db.scalar(select(Notification).where(Notification.id == notification_id).with_for_update())
    if row is None or row.status == "sent" or row.channel == "in_app":
        return row
    user = db.get(User, row.user_id)
    if user is None:
        return row
    s = get_settings()
    try:
        if s.notify_backend == "log":
            row.provider_message_id = f"log-{row.id}"
            log.info(
                "notification (log backend)",
                extra={
                    "notification_id": str(row.id),
                    "channel": row.channel,
                    "type": row.type,
                    "case_id": str(row.case_id),
                },
            )
        elif row.channel == "email":
            resp = _ses().send_email(
                FromEmailAddress=s.ses_from_address,
                Destination={"ToAddresses": [user.email]},
                Content={
                    "Simple": {
                        # UTF-8 throughout: without it SES assumes 7-bit ASCII and Amharic arrives garbled.
                        "Subject": {"Data": row.title, "Charset": "UTF-8"},
                        "Body": {
                            "Text": {"Data": f"{row.body}\n\n{link_for(row)}", "Charset": "UTF-8"},
                            "Html": {
                                "Data": _email_html(row.title, row.body, link_for(row), language_of(user)),
                                "Charset": "UTF-8",
                            },
                        },
                    }
                },
            )
            row.provider_message_id = resp.get("MessageId")
        elif row.channel == "sms":
            params = {
                "DestinationPhoneNumber": user.phone or "",
                "MessageBody": sms_text(row),
                "MessageType": "TRANSACTIONAL",
            }
            if s.sms_origination_identity:
                params["OriginationIdentity"] = s.sms_origination_identity
            resp = _sms().send_text_message(**params)
            row.provider_message_id = resp.get("MessageId")
        row.status = "sent"
        row.sent_at = datetime.now(UTC)
        row.error = None
    except Exception as exc:  # noqa: BLE001 - every failure is recorded (FR-NTF-05)
        row.status = "failed"
        row.error = f"{type(exc).__name__}: {exc}"[:500]
        log.warning("notification failed", extra={"notification_id": str(row.id), "channel": row.channel})
    db.flush()
    return row
