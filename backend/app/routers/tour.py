"""Public judge tour (no sign-in): the tour's sample cases, as each role sees them.

Only cases with a tour key are served, and nothing here names a patient. The dashboard is the
admin dashboard computed over the tour cases and the tour's own radiologists.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import settings_store
from app.config import get_settings
from app.db import get_session
from app.models import (
    AvailabilityWindow,
    Case,
    CaseStatusHistory,
    CaseStudy,
    Notification,
    RadiologistProfile,
    Report,
    User,
)
from app.services import metrics, reports, storage, tour, translation

router = APIRouter(tags=["tour"])


def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def _minutes(a: datetime | None, b: datetime | None) -> float | None:
    return round((b - a).total_seconds() / 60, 1) if a and b else None


def _night(t: datetime | None) -> bool:
    if t is None:
        return False
    h = t.astimezone(ZoneInfo(get_settings().clinical_timezone)).hour
    return not (metrics.DAY_START_HOUR <= h < metrics.DAY_END_HOUR)


def _person(db: Session, user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    profile = db.get(RadiologistProfile, user.id)
    return {
        "name": user.full_name,
        "role": user.role,
        "timezone": user.timezone,
        "country": profile.country if profile else "ET",
    }


def _summary(db: Session, case: Case, targets: dict[str, int], found: dict | None = None) -> dict[str, Any]:
    report = db.scalar(select(Report).where(Report.case_id == case.id, Report.status == "signed"))
    seen = db.scalar(
        select(Notification.read_at).where(
            Notification.case_id == case.id, Notification.type == "report.ready"
        )
    )
    studies = db.scalars(
        select(CaseStudy).where(CaseStudy.case_id == case.id, CaseStudy.ingest_status == "imported")
    ).all()
    return {
        "key": case.tour_key,
        "case_number": case.case_number,
        "modality": case.modality,
        "body_part": case.body_part,
        "priority": case.priority,
        "status": case.status,
        "clinical_history": case.clinical_history,
        "clinical_question": case.clinical_question,
        # FR-WEB-11: the English beside an Amharic referral (stored ones only: a public page
        # never calls Amazon Translate; the tour_text operator command makes them).
        "translations": {k[2]: v for k, v in (found or {}).items() if k[0] == "case" and k[1] == case.id},
        "submitted_at": _iso(case.submitted_at),
        "queued_at": _iso(case.queued_at),
        "claimed_at": _iso(case.first_claimed_at),
        "reported_at": _iso(case.reported_at),
        "target_due_at": _iso(case.target_due_at),
        "night": _night(case.submitted_at),
        "turnaround_minutes": _minutes(case.submitted_at, case.reported_at),
        "claimed_after_minutes": _minutes(case.submitted_at, case.first_claimed_at),
        "target_minutes": targets.get(case.priority),
        "radiologist": _person(db, db.get(User, report.radiologist_id)) if report else None,
        "physician_read_at": _iso(seen),
        "impression": report.sections.get("impression") if report else None,
        "studies": [
            {
                "study_instance_uid": s.study_instance_uid,
                "series_count": s.series_count,
                "instance_count": s.instance_count,
            }
            for s in studies
        ],
    }


def _story(db: Session, case: Case, targets: dict[str, int], found: dict) -> dict[str, Any]:
    out = _summary(db, case, targets, found)
    report = db.scalar(select(Report).where(Report.case_id == case.id, Report.status == "signed"))
    history = db.scalars(
        select(CaseStatusHistory)
        .where(CaseStatusHistory.case_id == case.id)
        .order_by(CaseStatusHistory.created_at)
    ).all()
    pdf_url = None
    if report and report.pdf_s3_key:
        try:
            pdf_url = storage.presign_get(report.pdf_s3_key, f"{case.case_number}-report.pdf", seconds=900)
        except Exception:  # noqa: BLE001  the tour still works without the PDF link
            pdf_url = None
    link = f"{get_settings().frontend_url.rstrip('/')}/cases/{case.id}"
    out.update(
        timeline=[{"status": h.to_status, "at": _iso(h.created_at)} for h in history],
        submitter=_person(db, db.get(User, case.submitter_id)),
        report={
            "sections": report.sections,
            "critical_finding": report.critical_finding,
            "signed_at": _iso(report.signed_at),
            "sha256": report.content_sha256,
            "hash_verified": reports.verify(report),
            "pdf_url": pdf_url,
            # FR-WEB-11: the report in Amharic for the referring physician, beside the original.
            "translations": {k[2]: v for k, v in found.items() if k[0] == "report" and k[1] == report.id},
        }
        if report
        else None,
        # What the referring physician receives by SMS (FR-NTF-01), worded as the PDF job words it.
        sms_preview=f"Report ready for case {case.case_number}. Your radiology report is signed. "
        f"Sign in to download it. {link}",
    )
    return out


@router.get("/tour")
def get_tour(response: Response, db: Session = Depends(get_session)) -> dict[str, Any]:
    response.headers["cache-control"] = "public, max-age=30"
    targets = settings_store.get(db, "target_turnaround_minutes")
    cases = db.scalars(
        select(Case).where(Case.tour_key.is_not(None)).order_by(Case.submitted_at.desc())
    ).all()
    by_key = {c.tour_key: c for c in cases}
    found = translation.for_cases(db, [(c, tour.texts(db, c)) for c in cases], create=False)
    users = tour.tour_users(db)
    physician = users.get("physician")
    inbox = []
    if physician is not None:
        rows = db.execute(
            select(Notification, Case.case_number)
            .join(Case, Case.id == Notification.case_id)
            .where(Notification.user_id == physician.id, Notification.channel == "in_app")
            .order_by(Notification.sent_at.desc())
        ).all()
        inbox = [
            {
                "title": n.title,
                "body": n.body,
                "case_number": num,
                "sent_at": _iso(n.sent_at),
                "read_at": _iso(n.read_at),
            }
            for n, num in rows
        ]
    radiologists = []
    for u in users.values():
        if u.role != "radiologist":
            continue
        w = db.scalar(select(AvailabilityWindow).where(AvailabilityWindow.radiologist_id == u.id).limit(1))
        radiologists.append(
            {
                **(_person(db, u) or {}),
                "shift": [w.start_local.strftime("%H:%M"), w.end_local.strftime("%H:%M")] if w else None,
                "reports": db.scalar(
                    select(func.count())
                    .select_from(Report)
                    .join(Case, Case.id == Report.case_id)
                    .where(Report.radiologist_id == u.id, Case.tour_key.is_not(None))
                ),
            }
        )
    platform = None
    if cases:
        first = min(c.submitted_at for c in cases if c.submitted_at).date()
        platform = metrics.dashboard(db, first, datetime.now(UTC).date(), tour=True)
        platform.pop("cases_per_radiologist", None)
    return {
        "story": _story(db, by_key[tour.STORY], targets, found) if tour.STORY in by_key else None,
        "waiting": _summary(db, by_key[tour.WAITING], targets, found) if tour.WAITING in by_key else None,
        "completed": [
            _summary(db, c, targets, found)
            for c in cases
            if c.tour_key not in (tour.STORY, tour.WAITING) and c.status == "reported"
        ],
        "inbox": inbox,
        "physician": _person(db, physician),
        "radiologists": radiologists,
        "platform": platform,
        "targets": targets,
        "attribution": tour.ATTRIBUTION,
    }
