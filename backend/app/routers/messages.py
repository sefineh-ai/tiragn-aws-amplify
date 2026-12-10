"""SRS 6.7: follow-up messages (FR-MSG) and in-app notifications (FR-NTF-04)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import audit
from app.access import Relation, load_case_for
from app.auth import client_ip, get_current_user
from app.db import get_session
from app.errors import not_found
from app.models import CaseFile, Message, Notification, User
from app.schemas import MessageIn, MessageOut, NotificationOut
from app.services import cases as svc
from app.services import notify, realtime, translation

router = APIRouter(tags=["messages"])
THREAD = {
    Relation.SUBMITTER,
    Relation.REFERRING_PHYSICIAN,
    Relation.CLAIMING_RADIOLOGIST,
    Relation.REPORTING_RADIOLOGIST,
    Relation.ADMIN,
}


@router.get("/cases/{case_id}/messages", response_model=list[MessageOut])
def list_messages(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> list[MessageOut]:
    case, _ = load_case_for(db, user, case_id, allowed=THREAD, ip=client_ip(request), action="message.list")
    rows = db.execute(
        select(Message, User.full_name, User.role, CaseFile.file_name, CaseFile.mime_type)
        .join(User, User.id == Message.sender_id)
        .outerjoin(CaseFile, CaseFile.id == Message.attachment_file_id)
        .where(Message.case_id == case_id)
        .order_by(Message.created_at)
    ).all()
    found = translation.for_case(
        db, case, [translation.Item("message", m.id, "body", m.body) for m, *_ in rows]
    )
    return [
        MessageOut.model_validate(m).model_copy(
            update={
                "sender_name": n,
                "sender_role": r,
                "attachment_name": fn,
                "attachment_mime": mt,
                "translations": {"body": tr} if (tr := found.get(("message", m.id, "body"))) else {},
            }
        )
        for m, n, r, fn, mt in rows
    ]


@router.post("/cases/{case_id}/messages", response_model=MessageOut, status_code=201)
def post_message(
    case_id: uuid.UUID,
    body: MessageIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> MessageOut:
    case, rel = load_case_for(
        db, user, case_id, allowed=THREAD - {Relation.ADMIN}, ip=client_ip(request), action="message.post"
    )
    svc.ensure_thread_open(db, case)  # FR-MSG-03
    if body.attachment_file_id:
        f = db.get(CaseFile, body.attachment_file_id)
        if (
            f is None
            or f.case_id != case.id
            or f.kind != "message_attachment"
            or f.uploaded_by != user.id
            or f.upload_status != "uploaded"
        ):
            raise not_found("Attachment")
    msg = Message(
        case_id=case.id, sender_id=user.id, body=body.body, attachment_file_id=body.attachment_file_id
    )
    db.add(msg)
    db.flush()
    db.refresh(msg)
    audit.record(
        db,
        user.id,
        "message.posted",
        case_id=case.id,
        target_type="message",
        target_id=str(msg.id),
        ip=client_ip(request),
    )
    others = [uid for uid in svc.participants(case, db) if uid != user.id]
    from app.models import Report

    report = db.scalar(select(Report).where(Report.case_id == case.id, Report.status == "signed"))
    if report and report.radiologist_id != user.id and report.radiologist_id not in others:
        others.append(report.radiologist_id)
    out = MessageOut.model_validate(msg).model_copy(
        update={
            "sender_name": user.full_name,
            "sender_role": user.role,
            "attachment_name": f.file_name if body.attachment_file_id else None,
            "attachment_mime": f.mime_type if body.attachment_file_id else None,
            "translations": {
                k[2]: v
                for k, v in translation.for_case(
                    db, case, [translation.Item("message", msg.id, "body", msg.body)]
                ).items()
            },
        }
    )
    realtime.push(db, others, "message.created", out.model_dump(mode="json"))
    for uid in others:
        other = db.get(User, uid)
        if other:
            notify.notify(
                db,
                other,
                "message.created",
                f"New message on case {case.case_number}",
                f"{user.full_name} sent a message.",
                case_id=case.id,
                dedupe=f"msg:{msg.id}",
            )
    return out


@router.get("/notifications", response_model=list[NotificationOut])
def list_notifications(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
    unread: bool = False,
    limit: int = Query(50, ge=1, le=200),
) -> list[Notification]:
    stmt = select(Notification).where(Notification.user_id == user.id, Notification.channel == "in_app")
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return list(db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit)))


@router.post("/notifications/read")
def mark_read(user: User = Depends(get_current_user), db: Session = Depends(get_session)) -> dict:
    n = db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    ).rowcount
    return {"marked": n}
