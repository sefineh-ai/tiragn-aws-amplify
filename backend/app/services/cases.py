"""Case lifecycle (SRS 4.1), claims (FR-CLM), escalation (FR-SHF-04) and routing (FR-Q).

Status flow: draft → submitted → ingesting → queued → claimed → in_review → reported → amended,
with side exits ingest_failed and cancelled. Every change writes case_status_history and an
audit row, and pushes `case.status_changed` to the people on the case.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, settings_store
from app.errors import ApiError, conflict
from app.models import Case, CaseStatusHistory, Claim, Escalation, Report, User
from app.services import coverage, notify, realtime, scheduler

log = logging.getLogger("tiragn.cases")

ALLOWED: dict[str, set[str]] = {
    "draft": {"submitted", "cancelled"},
    "submitted": {"ingesting", "queued", "ingest_failed", "cancelled"},
    "ingesting": {"queued", "ingest_failed"},
    "ingest_failed": {"submitted", "cancelled"},
    "queued": {"claimed", "cancelled"},
    "claimed": {"queued", "in_review", "reported"},
    "in_review": {"queued", "reported"},
    "reported": {"amended"},
    "amended": {"amended"},
    "cancelled": set(),
}
PRIORITY_ORDER = {"emergency": 0, "urgent": 1, "routine": 2}


def now() -> datetime:
    return datetime.now(UTC)


def participants(case: Case, db: Session) -> list[uuid.UUID]:
    ids = {case.submitter_id}
    if case.referring_physician_id:
        ids.add(case.referring_physician_id)
    claim = db.scalar(select(Claim).where(Claim.case_id == case.id, Claim.active))
    if claim:
        ids.add(claim.radiologist_id)
    return list(ids)


def transition(
    db: Session, case: Case, to: str, actor_id: uuid.UUID | None, reason: str | None = None
) -> None:
    if to not in ALLOWED.get(case.status, set()):
        raise conflict("invalid_status", f"A case that is {case.status} cannot become {to}")
    frm = case.status
    case.status = to
    ts = now()
    if to == "submitted":
        case.submitted_at = case.submitted_at or ts
    elif to == "queued":
        case.queued_at = ts
    elif to == "reported":
        case.reported_at = ts
    elif to == "cancelled":
        case.cancelled_at = ts
    db.add(
        CaseStatusHistory(case_id=case.id, from_status=frm, to_status=to, actor_id=actor_id, reason=reason)
    )
    audit.record(
        db,
        actor_id,
        f"case.{to}",
        case_id=case.id,
        target_type="case",
        target_id=str(case.id),
        details={"from": frm, "reason": reason} if reason else {"from": frm},
    )
    db.flush()
    realtime.push(
        db,
        participants(case, db),
        "case.status_changed",
        {"case_id": str(case.id), "status": to, "at": ts.isoformat()},
    )


# --------------------------------------------------------------------------- queueing


def target_due(db: Session, case: Case, start: datetime) -> datetime:
    minutes = settings_store.minutes_for(db, "target_turnaround_minutes", case.priority) or 1440
    return start + timedelta(minutes=minutes)


def eligible_for_case(db: Session, case: Case, *, on_duty_only: bool) -> list[coverage.Radiologist]:
    pool = coverage.on_duty(db) if on_duty_only else coverage.eligible_radiologists(db)
    return [r for r in pool if coverage.matches_case(r, case.modality, case.subspecialty)]


def queue_case(db: Session, case: Case, actor_id: uuid.UUID | None) -> None:
    """Make a case visible in the queue, alert on-duty radiologists and arm escalation."""
    transition(db, case, "queued", actor_id)
    if case.target_due_at is None:
        case.target_due_at = target_due(db, case, case.submitted_at or now())
    summary = queue_summary(db, case)
    on_duty = eligible_for_case(db, case, on_duty_only=True)
    realtime.push(db, [r.user_id for r in on_duty], "queue.case_added", summary)
    if case.priority == "emergency":  # FR-Q-06
        for r in on_duty:
            user = db.get(User, r.user_id)
            if user:
                notify.notify(
                    db,
                    user,
                    "queue.emergency",
                    f"Emergency case {case.case_number}",
                    f"New emergency {case.modality} {case.body_part} case is waiting.",
                    case_id=case.id,
                    dedupe=f"emergency:{case.id}",
                )
    arm_escalation(db, case)


def arm_escalation(db: Session, case: Case) -> None:
    after = settings_store.minutes_for(db, "escalation_after_minutes", case.priority)
    if after is None:
        return
    at = (case.queued_at or now()) + timedelta(minutes=after)
    scheduler.create("escalation", str(case.id), at, {"case_id": str(case.id)})


def queue_summary(db: Session, case: Case) -> dict[str, object]:
    """One queue row, for the real-time push after a claim or requeue (stored translations only)."""
    return queue_summaries(db, [case], translate=False)[0]


def queue_summaries(db: Session, cases: list[Case], *, translate: bool) -> list[dict[str, object]]:
    """Queue rows without patient identity (FR-SEC-01: no patient name before claim), in three
    queries whatever the number of cases. Only the queue page itself (`translate=True`) may call
    Amazon Translate, within one time budget for the whole page."""
    from app.models import CaseStudy
    from app.services import translation

    if not cases:
        return []
    found = translation.for_cases(
        db,
        [(c, [translation.Item("case", c.id, "clinical_question", c.clinical_question)]) for c in cases],
        create=translate,
    )
    images = dict(
        db.execute(
            select(CaseStudy.case_id, func.coalesce(func.sum(CaseStudy.instance_count), 0))
            .where(CaseStudy.case_id.in_([c.id for c in cases]))
            .group_by(CaseStudy.case_id)
        ).all()
    )
    ts = now()
    return [_queue_row(c, images.get(c.id, 0), found, ts) for c in cases]


def _queue_row(case: Case, images: int, found: dict, ts: datetime) -> dict[str, object]:
    question = {k: v for k, v in found.items() if k[1] == case.id}
    return {
        "id": str(case.id),
        "case_number": case.case_number,
        "priority": case.priority,
        "modality": case.modality,
        "body_part": case.body_part,
        "subspecialty": case.subspecialty,
        "image_count": int(images or 0),
        "clinical_question": case.clinical_question,
        "translations": {k[2]: v for k, v in question.items()},  # FR-WEB-11
        "queued_at": case.queued_at.isoformat() if case.queued_at else None,
        "minutes_waiting": int((ts - (case.queued_at or ts)).total_seconds() // 60),
        "target_due_at": case.target_due_at.isoformat() if case.target_due_at else None,
        "minutes_to_target": (
            int((case.target_due_at - ts).total_seconds() // 60) if case.target_due_at else None
        ),
    }


# --------------------------------------------------------------------------- claims


def claim(db: Session, case_id: uuid.UUID, radiologist: User, *, ip: str | None = None) -> Claim:
    """FR-CLM-01 / AC-03: atomic. The conditional UPDATE locks the row; a second concurrent
    claimer waits, then sees status != 'queued' and gets 409. The partial unique index on
    claims(case_id) WHERE active is a second guard."""
    case = db.get(Case, case_id)
    if case is None:
        raise ApiError(404, "not_found", "Case not found")
    rads = {r.user_id: r for r in coverage.eligible_radiologists(db)}
    profile_match = rads.get(radiologist.id)
    if profile_match is None or not coverage.matches_case(profile_match, case.modality, case.subspecialty):
        raise ApiError(403, "not_eligible", "This case does not match your modalities or subspecialties")

    # FR-CLM-05: one case at a time. Lock the radiologist's own row first, so two claims sent
    # at once by the same person are counted one after the other, never both allowed.
    db.execute(select(User.id).where(User.id == radiologist.id).with_for_update())
    current = db.scalar(select(Claim.case_id).where(Claim.radiologist_id == radiologist.id, Claim.active))
    if current is not None:
        raise conflict(
            "claim_limit",
            "Finish the report on your current case, or release it, before taking another.",
            {"case_id": str(current)},
        )

    ts = now()
    won = db.execute(
        update(Case)
        .where(Case.id == case_id, Case.status == "queued", Case.tour_key.is_(None))
        .values(status="claimed", first_claimed_at=func.coalesce(Case.first_claimed_at, ts))
        .returning(Case.id)
    ).scalar()
    if won is None:
        raise conflict("case_already_claimed", "This case was already claimed by another radiologist")
    db.refresh(case)
    timeout = settings_store.minutes_for(db, "claim_timeout_minutes", case.priority) or 60
    new_claim = Claim(
        case_id=case.id, radiologist_id=radiologist.id, expires_at=ts + timedelta(minutes=timeout)
    )
    db.add(new_claim)
    try:
        db.flush()
    except IntegrityError as exc:
        raise conflict(
            "case_already_claimed", "This case was already claimed by another radiologist"
        ) from exc
    db.add(
        CaseStatusHistory(case_id=case.id, from_status="queued", to_status="claimed", actor_id=radiologist.id)
    )
    audit.record(
        db,
        radiologist.id,
        "claim.created",
        case_id=case.id,
        target_type="claim",
        target_id=str(new_claim.id),
        ip=ip,
        details={"expires_at": new_claim.expires_at.isoformat()},
    )
    scheduler.delete("escalation", str(case.id))
    scheduler.create(
        "claim",
        str(new_claim.id),
        new_claim.expires_at,
        {"claim_id": str(new_claim.id), "case_id": str(case.id)},
    )
    everyone = [r.user_id for r in rads.values()]
    realtime.push(db, everyone, "queue.case_removed", {"case_id": str(case.id)})  # FR-CLM-02
    realtime.push(
        db,
        participants(case, db),
        "case.status_changed",
        {"case_id": str(case.id), "status": "claimed", "at": ts.isoformat()},
    )
    return new_claim


def active_claim(db: Session, case_id: uuid.UUID, *, lock: bool = False) -> Claim | None:
    stmt = select(Claim).where(Claim.case_id == case_id, Claim.active)
    if lock:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def end_claim(db: Session, claim_row: Claim, reason: str) -> None:
    claim_row.active = False
    claim_row.released_at = now()
    claim_row.release_reason = reason
    scheduler.delete("claim", str(claim_row.id))
    db.flush()


def release(
    db: Session,
    case: Case,
    actor: User,
    reason: str,
    *,
    ip: str | None = None,
    action: str = "claim.released",
) -> None:
    """FR-CLM-03 / FR-ADM-03: the case returns to the queue."""
    claim_row = active_claim(db, case.id, lock=True)
    if claim_row is None:
        raise conflict("no_active_claim", "This case has no active claim")
    end_claim(db, claim_row, reason)
    audit.record(
        db,
        actor.id,
        action,
        case_id=case.id,
        target_type="claim",
        target_id=str(claim_row.id),
        ip=ip,
        details={"reason": reason},
    )
    _requeue(db, case, actor.id, reason)


def _requeue(db: Session, case: Case, actor_id: uuid.UUID | None, reason: str) -> None:
    transition(db, case, "queued", actor_id, reason)
    summary = queue_summary(db, case)
    realtime.push(
        db, [r.user_id for r in eligible_for_case(db, case, on_duty_only=True)], "queue.case_added", summary
    )
    arm_escalation(db, case)


def expire_claim(db: Session, claim_id: uuid.UUID) -> bool:
    """FR-CLM-04 / AC-04. Idempotent: only an active, overdue claim with no saved draft expires."""
    claim_row = db.scalar(select(Claim).where(Claim.id == claim_id).with_for_update())
    if claim_row is None or not claim_row.active or claim_row.expires_at > now() + timedelta(seconds=5):
        return False
    has_draft = db.scalar(
        select(Report.id).where(
            Report.case_id == claim_row.case_id,
            Report.radiologist_id == claim_row.radiologist_id,
            Report.updated_at >= claim_row.claimed_at,
        )
    )
    if has_draft is not None:
        return False
    case = db.scalar(select(Case).where(Case.id == claim_row.case_id).with_for_update())
    if case is None or case.status != "claimed":
        return False
    end_claim(db, claim_row, "expired")
    audit.record(db, None, "claim.expired", case_id=case.id, target_type="claim", target_id=str(claim_row.id))
    _requeue(db, case, None, "claim expired")
    return True


# --------------------------------------------------------------------------- escalation


def escalate(db: Session, case_id: uuid.UUID) -> Escalation | None:
    """FR-SHF-04 / AC-07. Idempotent: only a still-queued case escalates, once per level."""
    case = db.scalar(select(Case).where(Case.id == case_id).with_for_update())
    if case is None or case.status != "queued":
        return None
    after = settings_store.minutes_for(db, "escalation_after_minutes", case.priority)
    if (
        after is None
        or case.queued_at is None
        or now() < case.queued_at + timedelta(minutes=after) - timedelta(seconds=5)
    ):
        return None
    already = db.scalar(
        select(Escalation.id).where(Escalation.case_id == case.id, Escalation.triggered_at >= case.queued_at)
    )
    if already is not None:
        return None  # one escalation per queueing; re-queueing re-arms it
    level = (db.scalar(select(func.max(Escalation.level)).where(Escalation.case_id == case.id)) or 0) + 1
    targets = [
        r
        for r in eligible_for_case(db, case, on_duty_only=False)
        if coverage.is_on_duty(r, now()) or r.escalation_opt_in
    ]
    admins = db.scalars(select(User).where(User.role == "admin", User.status == "active")).all()
    user_ids = list({*(r.user_id for r in targets), *(a.id for a in admins)})
    esc = Escalation(case_id=case.id, level=level, notified_user_ids=user_ids)
    db.add(esc)
    db.flush()
    waited = int((now() - case.queued_at).total_seconds() // 60)
    for uid in user_ids:
        user = db.get(User, uid)
        if user:
            notify.notify(
                db,
                user,
                "case.escalated",
                f"Escalated: {case.priority} case {case.case_number}",
                f"Unclaimed for {waited} minutes. {case.modality} {case.body_part}.",
                case_id=case.id,
                dedupe=f"escalation:{esc.id}",
            )
    realtime.push(
        db,
        user_ids,
        "case.escalated",
        {"case_id": str(case.id), "priority": case.priority, "minutes_waiting": waited},
    )
    audit.record(
        db,
        None,
        "case.escalated",
        case_id=case.id,
        target_type="case",
        target_id=str(case.id),
        details={"level": level, "notified": len(user_ids), "minutes_waiting": waited},
    )
    return esc


def sweep_timers(db: Session) -> dict[str, int]:
    """Local stand-in for EventBridge Scheduler, and a safety net in AWS: fire overdue timers."""
    expired = 0
    for cid in db.scalars(select(Claim.id).where(Claim.active, Claim.expires_at <= now())).all():
        expired += int(expire_claim(db, cid))
    escalated = 0
    rows = (
        db.execute(
            text(
                "select c.id from public.cases c where c.status = 'queued' and c.priority in ('emergency','urgent') "
                "and c.tour_key is null "
                "and not exists (select 1 from public.escalations e where e.case_id = c.id and e.triggered_at >= c.queued_at)"
            )
        )
        .scalars()
        .all()
    )
    for cid in rows:
        escalated += int(escalate(db, cid) is not None)
    from app.services import tour

    return {
        "claims_expired": expired,
        "escalated": escalated,
        **resend_lost_work(db),
        "tour_refreshed": tour.keep_waiting_fresh(db),
    }


def resend_lost_work(db: Session) -> dict[str, int]:
    """Messages go to SQS after commit; if a send failed, the rows show it. Re-send the work
    for anything left waiting for more than 5 minutes. Every worker is idempotent."""
    from app.models import Addendum, CaseFile, Notification
    from app.services import queue

    cutoff = now() - timedelta(minutes=5)
    stuck_cases = db.scalars(
        select(Case.id).where(
            Case.status == "submitted",
            Case.submitted_at < cutoff,
            Case.id.in_(
                select(CaseFile.case_id).where(
                    CaseFile.kind == "dicom_upload", CaseFile.upload_status == "uploaded"
                )
            ),
        )
    ).all()
    for cid in stuck_cases:
        queue.enqueue_ingest(db, str(cid))
    pdfs = db.scalars(
        select(Report.id).where(
            Report.status == "signed", Report.pdf_s3_key.is_(None), Report.signed_at < cutoff
        )
    ).all()
    for rid in pdfs:
        queue.enqueue_pdf(db, "report", str(rid))
    adds = db.execute(
        select(Addendum.id, Addendum.report_id).where(
            Addendum.pdf_s3_key.is_(None), Addendum.signed_at < cutoff
        )
    ).all()
    for aid, rid in adds:
        queue.enqueue_pdf(db, "addendum", str(rid), str(aid))
    notes = db.scalars(
        select(Notification.id).where(
            Notification.status == "queued",
            Notification.created_at < cutoff,
            Notification.created_at > now() - timedelta(days=1),
        )
    ).all()
    for nid in notes:
        queue.enqueue_notification(db, str(nid))
    return {
        "ingest_resent": len(stuck_cases),
        "pdf_resent": len(pdfs) + len(adds),
        "notifications_resent": len(notes),
    }


def ensure_thread_open(db: Session, case: Case) -> None:
    """FR-MSG-03: messages (and their attachments) open once the case is submitted and close
    a set number of days after the report is signed."""
    if case.status in {"draft", "cancelled"}:
        raise ApiError(409, "thread_closed", "Messages open once the case is submitted")
    days = int(settings_store.get(db, "message_thread_open_days"))
    if case.reported_at and datetime.now(UTC) > case.reported_at + timedelta(days=days):
        raise ApiError(409, "thread_closed", f"This thread closed {days} days after the report was signed")
