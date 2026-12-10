"""SRS 6.6: templates, drafts, signing and addenda (FR-RPT, FR-NTF-02, FR-SEC-12)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit
from app.access import Relation, load_case_for
from app.auth import client_ip, get_current_user, reauthenticate, require_roles
from app.config import get_settings
from app.db import after_commit, get_session
from app.errors import ApiError, conflict, not_found
from app.logging import metric
from app.models import Addendum, Case, Report, ReportTemplate, User
from app.routers.cases import report_out
from app.schemas import AddendumIn, ReportCreateIn, ReportOut, ReportUpdateIn, SignIn, TemplateOut
from app.services import cases as svc
from app.services import metrics, queue, reports, scheduler, signing, storage, translation

router = APIRouter(tags=["reports"])
Radiologist = Depends(require_roles("radiologist"))


@router.get("/report-templates", response_model=list[TemplateOut])
def templates(
    user: User = Radiologist,
    db: Session = Depends(get_session),
    modality: str | None = Query(None, max_length=5),
    body_part: str | None = Query(None, max_length=60),
) -> list[ReportTemplate]:
    rows = list(db.scalars(select(ReportTemplate).where(ReportTemplate.active).order_by(ReportTemplate.name)))
    if modality:
        family = {"CR", "DX"} if modality in {"CR", "DX"} else {modality}
        exact = [
            t
            for t in rows
            if t.modality in family and (not body_part or t.body_part.upper() == body_part.upper())
        ]
        rows = exact + [t for t in rows if t not in exact and t.modality == "OT"]
    return rows


def _claimed_case(db: Session, user: User, case_id: uuid.UUID, request: Request, action: str) -> Case:
    case, _ = load_case_for(
        db,
        user,
        case_id,
        allowed={Relation.CLAIMING_RADIOLOGIST},
        ip=client_ip(request),
        action=action,
        for_update=True,
    )
    return case


def _report_for(
    db: Session, user: User, report_id: uuid.UUID, request: Request, action: str
) -> tuple[Report, Case]:
    report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
    if report is None:
        raise not_found("Report")
    case = _claimed_case(db, user, report.case_id, request, action)
    return report, case


@router.post("/cases/{case_id}/report", response_model=ReportOut, status_code=201)
def create_report(
    case_id: uuid.UUID,
    body: ReportCreateIn,
    request: Request,
    user: User = Radiologist,
    db: Session = Depends(get_session),
) -> ReportOut:
    case = _claimed_case(db, user, case_id, request, "report.create")
    existing = db.scalar(select(Report).where(Report.case_id == case.id).with_for_update())
    if existing is not None:
        if existing.status == "signed":
            raise conflict("report_exists", "This case already has a signed report")
        # A draft left by a radiologist who released the case: the new claimer takes it over.
        existing.radiologist_id = user.id
        db.flush()
        _draft_saved(db, case, user, existing, request)
        return report_out(db, existing, translate=False)  # type: ignore[return-value]
    template = db.get(ReportTemplate, body.template_id) if body.template_id else None
    # FR-WEB-11: the report is written in English, so a history written in Amharic starts translated.
    history = translation.english(db, case, "clinical_history", case.clinical_history)
    sections = reports.initial_sections(template.sections if template else [], history)
    report = Report(
        case_id=case.id,
        radiologist_id=user.id,
        template_id=template.id if template else None,
        sections=sections,
    )
    db.add(report)
    db.flush()
    db.refresh(report)
    _draft_saved(db, case, user, report, request)
    return report_out(db, report, translate=False)  # type: ignore[return-value]


def _draft_saved(db: Session, case: Case, user: User, report: Report, request: Request) -> None:
    """A saved draft stops claim expiry (FR-CLM-04) and moves the case to In review."""
    claim = svc.active_claim(db, case.id)
    if claim is not None:
        scheduler.delete("claim", str(claim.id))
    if case.status == "claimed":
        svc.transition(db, case, "in_review", user.id)
    audit.record(
        db,
        user.id,
        "report.saved",
        case_id=case.id,
        target_type="report",
        target_id=str(report.id),
        ip=client_ip(request),
    )


@router.put("/reports/{report_id}", response_model=ReportOut)
def save_report(
    report_id: uuid.UUID,
    body: ReportUpdateIn,
    request: Request,
    user: User = Radiologist,
    db: Session = Depends(get_session),
) -> ReportOut:
    """FR-RPT-03: auto-save target (every 15 s and on section change)."""
    report, case = _report_for(db, user, report_id, request, "report.save")
    if report.status == "signed":
        raise conflict("report_signed", "A signed report cannot change; add an addendum")
    report.sections = reports.clean_sections(body.sections)
    report.critical_finding = body.critical_finding
    db.flush()
    _draft_saved(db, case, user, report, request)
    return report_out(db, report, translate=False)  # type: ignore[return-value]


@router.post("/reports/{report_id}/sign", response_model=ReportOut)
def sign_report(
    report_id: uuid.UUID,
    body: SignIn,
    request: Request,
    user: User = Radiologist,
    db: Session = Depends(get_session),
) -> ReportOut:
    """FR-RPT-05: re-authenticate (password, plus TOTP when it is on), lock, hash; then PDF and delivery."""
    report, case = _report_for(db, user, report_id, request, "report.sign")
    if report.status == "signed":
        raise conflict("report_signed", "This report is already signed")
    if not (report.sections.get("findings", "").strip() and report.sections.get("impression", "").strip()):
        raise ApiError(422, "report_incomplete", "Findings and Impression are required before signing")
    reauthenticate(user.email, body.password, body.totp_code)  # TOTP too, when it is on
    signed_at = datetime.now(UTC).replace(microsecond=0)
    report.content_sha256 = reports.report_hash(report, signed_at)
    report.kms_signature, report.kms_key_id = signing.sign_digest(report.content_sha256)
    report.signed_at = signed_at
    report.status = "signed"
    db.flush()
    claim = svc.active_claim(db, case.id, lock=True)
    if claim is not None:
        svc.end_claim(db, claim, "reported")
    svc.transition(db, case, "reported", user.id)
    audit.record(
        db,
        user.id,
        "report.signed",
        case_id=case.id,
        target_type="report",
        target_id=str(report.id),
        ip=client_ip(request),
        details={"critical": report.critical_finding, "sha256": report.content_sha256},
    )
    queue.enqueue_pdf(db, "report", str(report.id))  # PDF, then email/SMS (FR-RPT-06, FR-NTF-01)
    if case.submitted_at and case.tour_key is None:
        # Turnaround as a CloudWatch metric by shift, so night can be compared with day (CLAUDE.md "Impact").
        minutes = round((signed_at - case.submitted_at).total_seconds() / 60, 1)
        env, shift = get_settings().environment, metrics.shift_of(case.submitted_at)
        after_commit(db, lambda: metric("ReportTurnaroundMinutes", minutes, Environment=env, Shift=shift))
    return report_out(db, report, translate=False)  # type: ignore[return-value]


@router.post("/reports/{report_id}/addenda", response_model=ReportOut, status_code=201)
def add_addendum(
    report_id: uuid.UUID,
    body: AddendumIn,
    request: Request,
    user: User = Radiologist,
    db: Session = Depends(get_session),
) -> ReportOut:
    """FR-RPT-07, AC-09: the original stays unchanged; the addendum is signed and delivered."""
    report = db.scalar(select(Report).where(Report.id == report_id).with_for_update())
    if report is None:
        raise not_found("Report")
    case, _ = load_case_for(
        db,
        user,
        report.case_id,
        allowed={Relation.REPORTING_RADIOLOGIST},
        ip=client_ip(request),
        action="addendum.create",
        for_update=True,
    )
    reauthenticate(user.email, body.password, body.totp_code)  # TOTP too, when it is on
    add = Addendum(
        id=uuid.uuid4(), report_id=report.id, radiologist_id=user.id, text=body.text, content_sha256="pending"
    )
    signed_at = datetime.now(UTC).replace(microsecond=0)
    add.signed_at = signed_at
    add.content_sha256 = reports.addendum_hash(add, signed_at)
    add.kms_signature, add.kms_key_id = signing.sign_digest(add.content_sha256)
    db.add(add)
    db.flush()
    svc.transition(db, case, "amended", user.id)
    audit.record(
        db,
        user.id,
        "addendum.signed",
        case_id=case.id,
        target_type="addendum",
        target_id=str(add.id),
        ip=client_ip(request),
    )
    queue.enqueue_pdf(db, "addendum", str(report.id), str(add.id))
    return report_out(db, report, translate=False)  # type: ignore[return-value]


@router.get("/reports/{report_id}/pdf")
def report_pdf(
    report_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
    addendum_id: uuid.UUID | None = None,
) -> dict:
    """FR-NTF-02, AC-06: a fresh 15-minute link, issued only after the access check."""
    report = db.get(Report, report_id)
    if report is None or report.status != "signed":
        raise not_found("Report")
    load_case_for(
        db,
        user,
        report.case_id,
        allowed={
            Relation.SUBMITTER,
            Relation.REFERRING_PHYSICIAN,
            Relation.REPORTING_RADIOLOGIST,
            Relation.ADMIN,
        },
        ip=client_ip(request),
        action="report.download",
    )
    reports.verify(report)  # FR-SEC-12: alert on mismatch
    key = report.pdf_s3_key
    if addendum_id:
        add = db.get(Addendum, addendum_id)
        if add is None or add.report_id != report.id:
            raise not_found("Addendum")
        key = add.pdf_s3_key
    if not key:
        raise ApiError(409, "pdf_pending", "The PDF is still being generated. Try again in a moment.")
    audit.record(
        db,
        user.id,
        "report.downloaded",
        case_id=report.case_id,
        target_type="report",
        target_id=str(report.id),
        ip=client_ip(request),
    )
    case = db.get(Case, report.case_id)
    name = f"{case.case_number if case else 'report'}.pdf"
    return {"url": storage.presign_get(key, name), "expires_in": 900}
