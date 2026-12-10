"""SRS 6.3: cases and resumable uploads (FR-SUB, FR-SEC-07, FR-SEC-09, FR-NTF-02)."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app import audit, settings_store
from app.access import Relation, load_case_for
from app.auth import client_ip, get_current_user, require_roles
from app.db import get_session
from app.errors import ApiError, bad_request, conflict, not_found
from app.models import (
    Addendum,
    Case,
    CaseFile,
    CaseStatusHistory,
    CaseStudy,
    Claim,
    RadiologistProfile,
    Report,
    User,
)
from app.schemas import (
    AddendumOut,
    CaseIn,
    CaseOut,
    CaseSummaryOut,
    ClaimOut,
    ReportOut,
    UploadPartsIn,
    UploadStartIn,
    UploadStartOut,
    UploadStatusOut,
)
from app.services import cases as svc
from app.services import filecheck, queue, reports, storage, translation

router = APIRouter(tags=["cases"])
Submitter = Depends(require_roles("patient", "physician"))
OWNERS = {Relation.SUBMITTER, Relation.REFERRING_PHYSICIAN}


def _safe_name(name: str) -> str:
    base = name.replace("\\", "/").split("/")[-1]
    return re.sub(r"[^A-Za-z0-9._-]", "_", base)[:120] or "file"


def report_out(
    db: Session, report: Report | None, case: Case | None = None, *, translate: bool = True
) -> ReportOut | None:
    """`translate=False` (signing, addenda, draft saves) returns stored translations only: the
    report row is locked then, and the patient's next view makes any that are missing."""
    if report is None:
        return None
    out = ReportOut.model_validate(report)
    out.has_pdf = bool(report.pdf_s3_key)
    out.integrity_ok = reports.verify(report)
    adds = db.scalars(
        select(Addendum).where(Addendum.report_id == report.id).order_by(Addendum.signed_at)
    ).all()
    out.addenda = [AddendumOut.model_validate(a) for a in adds]
    case = case or db.get(Case, report.case_id)
    if case is not None and report.status == "signed":  # FR-WEB-11: drafts change as they are typed
        Item = translation.Item
        items = [Item("report", report.id, k, v) for k, v in report.sections.items() if v]
        items += [Item("addendum", a.id, "text", a.text) for a in adds]
        found = translation.for_case(db, case, items, create=translate)
        out.translations = {k[2]: v for k, v in found.items() if k[0] == "report"}
        for a in out.addenda:
            if (tr := found.get(("addendum", a.id, "text"))) is not None:
                a.translations = {"text": tr}
    rad = db.get(User, report.radiologist_id)
    prof = db.get(RadiologistProfile, report.radiologist_id)
    if rad:  # FR-VER-05: verified badge
        out.radiologist = {
            "name": rad.full_name,
            "country": prof.country if prof else None,
            "subspecialties": prof.subspecialties if prof else [],
            "verified": bool(prof and prof.verification_status == "approved"),
        }
    return out


def case_out(db: Session, case: Case, rel: set[Relation]) -> CaseOut:
    out = CaseOut.model_validate(case)
    out.studies = list(db.scalars(select(CaseStudy).where(CaseStudy.case_id == case.id)))  # type: ignore[arg-type]
    out.files = list(
        db.scalars(
            select(CaseFile)
            .where(CaseFile.case_id == case.id, CaseFile.kind != "dicom_upload")
            .order_by(CaseFile.created_at)
        )
    )  # type: ignore[arg-type]
    dicom = db.scalars(
        select(CaseFile).where(CaseFile.case_id == case.id, CaseFile.kind == "dicom_upload")
    ).all()
    out.files += list(dicom)  # type: ignore[arg-type]
    out.history = list(
        db.scalars(
            select(CaseStatusHistory)
            .where(CaseStatusHistory.case_id == case.id)
            .order_by(CaseStatusHistory.created_at)
        )
    )  # type: ignore[arg-type]
    out.my_relations = sorted(r.value for r in rel)
    claim = svc.active_claim(db, case.id)
    out.claim = ClaimOut.model_validate(claim) if claim else None
    out.report = report_out(db, db.scalar(select(Report).where(Report.case_id == case.id)), case)
    found = translation.for_case(
        db,
        case,
        [
            translation.Item("case", case.id, "clinical_history", case.clinical_history),
            translation.Item("case", case.id, "clinical_question", case.clinical_question),
        ],
    )
    out.translations = {k[2]: v for k, v in found.items()}
    return out


@router.post("/cases", response_model=CaseOut, status_code=201)
def create_case(
    body: CaseIn, request: Request, user: User = Submitter, db: Session = Depends(get_session)
) -> CaseOut:
    """FR-SUB-01, FR-SUB-06: a physician submits on behalf of a patient and stays the owner."""
    physician_id = user.id if user.role == "physician" else None
    if body.referring_physician_email and user.role == "patient":
        doc = db.scalar(
            select(User).where(
                func.lower(User.email) == body.referring_physician_email.lower(),
                User.role == "physician",
                User.status == "active",
            )
        )
        if doc is None:
            raise bad_request("physician_not_found", "No physician account uses that email")
        physician_id = doc.id
    case = Case(
        submitter_id=user.id,
        referring_physician_id=physician_id,
        **body.model_dump(exclude={"referring_physician_email"}),
    )
    db.add(case)
    db.flush()
    db.refresh(case)
    db.add(CaseStatusHistory(case_id=case.id, from_status=None, to_status="draft", actor_id=user.id))
    audit.record(
        db,
        user.id,
        "case.created",
        case_id=case.id,
        target_type="case",
        target_id=str(case.id),
        ip=client_ip(request),
    )
    return case_out(db, case, {Relation.SUBMITTER})


@router.get("/cases", response_model=list[CaseSummaryOut])
def list_cases(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
    status: str | None = Query(None, max_length=20),
    priority: str | None = Query(None, max_length=20),
    modality: str | None = Query(None, max_length=5),
    radiologist_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[Case]:
    """Own cases; admins see all with filters (FR-SUB-08, FR-ADM-02); radiologists see the cases
    they claimed or reported."""
    stmt = select(Case)
    if user.role == "admin":
        pass
    elif user.role == "radiologist":
        stmt = stmt.where(
            or_(
                Case.id.in_(select(Claim.case_id).where(Claim.radiologist_id == user.id)),
                Case.id.in_(select(Report.case_id).where(Report.radiologist_id == user.id)),
            )
        )
    else:
        stmt = stmt.where(or_(Case.submitter_id == user.id, Case.referring_physician_id == user.id))
    if status:
        stmt = stmt.where(Case.status == status)
    if priority:
        stmt = stmt.where(Case.priority == priority)
    if modality:
        stmt = stmt.where(Case.modality == modality)
    if radiologist_id and user.role == "admin":
        stmt = stmt.where(
            or_(
                Case.id.in_(select(Claim.case_id).where(Claim.radiologist_id == radiologist_id)),
                Case.id.in_(select(Report.case_id).where(Report.radiologist_id == radiologist_id)),
            )
        )
    if date_from:
        stmt = stmt.where(Case.created_at >= date_from)
    if date_to:
        stmt = stmt.where(func.date(Case.created_at) <= date_to)
    if user.role == "radiologist":
        # Radiologists see the queue summary only until they hold or held the case (FR-SEC-01);
        # these are exactly those cases.
        pass
    return list(db.scalars(stmt.order_by(Case.created_at.desc()).limit(limit)))


@router.get("/cases/{case_id}", response_model=CaseOut)
def get_case(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> CaseOut:
    case, rel = load_case_for(db, user, case_id, ip=client_ip(request), action="case.view")
    audit.record(
        db,
        user.id,
        "case.viewed",
        case_id=case.id,
        target_type="case",
        target_id=str(case.id),
        ip=client_ip(request),
    )
    return case_out(db, case, rel)


# --------------------------------------------------------------------------- uploads


ATTACHMENT_MAX_BYTES = 20 * 1024**2
_FOLDER = {"image": "images", "document": "documents", "message_attachment": "messages"}
# FR-MSG-02: everyone who may post in the case's thread may attach a file to a message.
THREAD_POSTERS = {
    Relation.SUBMITTER,
    Relation.REFERRING_PHYSICIAN,
    Relation.CLAIMING_RADIOLOGIST,
    Relation.REPORTING_RADIOLOGIST,
}


def _attachment_case(db: Session, user: User, case_id: uuid.UUID, request: Request) -> Case:
    case, _ = load_case_for(
        db, user, case_id, allowed=THREAD_POSTERS, ip=client_ip(request), action="message.attach"
    )
    svc.ensure_thread_open(db, case)
    return case


def _owned_draft(
    db: Session, user: User, case_id: uuid.UUID, request: Request, statuses=("draft", "ingest_failed")
) -> Case:
    case, _ = load_case_for(db, user, case_id, allowed=OWNERS, ip=client_ip(request), action="case.upload")
    if case.status not in statuses:
        raise conflict("case_not_editable", "Files can only be added before the case is submitted")
    return case


def _check_daily_limit(db: Session, user: User, size: int) -> None:
    """FR-SEC-09: at most `max_daily_upload_bytes_per_user` (1 GB) per person in any 24 hours.
    Every file counts from the moment its upload starts, except files we rejected."""
    limit = int(settings_store.get(db, "max_daily_upload_bytes_per_user"))
    gb = f"{limit / 1024**3:g} GB" if limit >= 1024**3 else f"{limit // 1024**2} MB"
    if size > limit:
        raise bad_request(
            "daily_upload_limit", f"A file can be at most {gb}, the most one person can upload in a day"
        )
    since = datetime.now(UTC) - timedelta(hours=24)
    rows = db.execute(
        select(CaseFile.created_at, CaseFile.size_bytes)
        .where(
            CaseFile.uploaded_by == user.id, CaseFile.created_at > since, CaseFile.upload_status != "rejected"
        )
        .order_by(CaseFile.created_at)
    ).all()
    used = sum(r.size_bytes for r in rows)
    if used + size <= limit:
        return
    # When enough of today's uploads are more than 24 hours old for this file to fit.
    freed, retry_at = 0, None
    for r in rows:
        freed += r.size_bytes
        if used - freed + size <= limit:
            retry_at = r.created_at + timedelta(hours=24)
            break
    raise bad_request(
        "daily_upload_limit",
        f"You can upload up to {gb} in 24 hours, and you have {max(limit - used, 0) // 1024**2} MB left.",
        {"limit_bytes": limit, "used_bytes": used, "retry_at": retry_at.isoformat() if retry_at else None},
    )


@router.post("/cases/{case_id}/uploads", response_model=UploadStartOut, status_code=201)
def start_upload(
    case_id: uuid.UUID,
    body: UploadStartIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> UploadStartOut:
    """FR-SUB-04: start a multipart upload; the browser PUTs parts straight to S3.
    FR-MSG-02: message attachments go the same way, from anyone in the thread, after submission."""
    if body.kind == "message_attachment":
        case = _attachment_case(db, user, case_id, request)
        if body.size_bytes > ATTACHMENT_MAX_BYTES:
            raise bad_request("attachment_too_large", "An attachment can be at most 20 MB")
    else:
        case = _owned_draft(db, user, case_id, request)
    used = (
        db.scalar(
            select(func.coalesce(func.sum(CaseFile.size_bytes), 0)).where(
                CaseFile.case_id == case.id, CaseFile.upload_status != "rejected"
            )
        )
        or 0
    )
    limit = int(settings_store.get(db, "max_case_upload_bytes"))
    if used + body.size_bytes > limit:  # FR-SEC-09
        raise bad_request("case_too_large", f"A case can hold at most {limit // 1024**2} MB")
    _check_daily_limit(db, user, body.size_bytes)
    file_id = uuid.uuid4()
    prefix = (
        f"uploads/{case.id}/{file_id}"
        if body.kind == "dicom_upload"
        else f"cases/{case.id}/{_FOLDER[body.kind]}/{file_id}"
    )
    key = f"{prefix}/{_safe_name(body.file_name)}"
    upload_id = storage.create_multipart(key, body.content_type or "application/octet-stream")
    n = storage.part_count(body.size_bytes)
    db.add(
        CaseFile(
            id=file_id,
            case_id=case.id,
            kind=body.kind,
            s3_key=key,
            s3_upload_id=upload_id,
            file_name=body.file_name[:255],
            mime_type=body.content_type or "application/octet-stream",
            size_bytes=body.size_bytes,
            uploaded_by=user.id,
        )
    )
    db.flush()
    first = list(range(1, min(n, 20) + 1))
    return UploadStartOut(
        file_id=file_id,
        upload_id=upload_id,
        part_size=storage.get_settings().multipart_part_size,
        part_count=n,
        parts=storage.presign_parts(key, upload_id, first),
    )


def _uploading_file(
    db: Session, user: User, case_id: uuid.UUID, file_id: uuid.UUID, request: Request
) -> CaseFile:
    f = db.get(CaseFile, file_id)
    if f is not None and f.case_id == case_id and f.kind == "message_attachment":
        _attachment_case(db, user, case_id, request)
        if f.uploaded_by != user.id:
            raise not_found("Upload")
    else:
        _owned_draft(db, user, case_id, request)
    if f is None or f.case_id != case_id:
        raise not_found("Upload")
    if f.upload_status != "uploading" or not f.s3_upload_id:
        raise conflict("upload_finished", "This upload is already finished")
    return f


@router.post("/cases/{case_id}/uploads/{file_id}/parts", response_model=UploadStatusOut)
def upload_parts(
    case_id: uuid.UUID,
    file_id: uuid.UUID,
    body: UploadPartsIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> UploadStatusOut:
    """Resume (NFR-04, AC-02): which parts S3 already has, and fresh URLs for the rest."""
    f = _uploading_file(db, user, case_id, file_id, request)
    assert f.s3_upload_id
    done = [p["PartNumber"] for p in storage.list_parts(f.s3_key, f.s3_upload_id)]
    total = storage.part_count(f.size_bytes)
    wanted = [n for n in body.part_numbers if 1 <= n <= total]
    return UploadStatusOut(
        file_id=f.id, uploaded_parts=done, parts=storage.presign_parts(f.s3_key, f.s3_upload_id, wanted)
    )


@router.post("/cases/{case_id}/uploads/{file_id}/complete")
def complete_upload(
    case_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    """Complete the multipart upload, then check the type by content (FR-SEC-09, FR-SUB-05)."""
    f = _uploading_file(db, user, case_id, file_id, request)
    assert f.s3_upload_id
    try:
        size = storage.complete_multipart(f.s3_key, f.s3_upload_id)
    except ValueError as exc:
        raise bad_request("no_parts", "Nothing was uploaded for this file") from exc
    declared = f.size_bytes
    f.size_bytes = size
    f.s3_upload_id = None
    if size > declared:
        # Presigned part URLs cannot cap a part's size, so the limit is enforced here: the
        # case and attachment limits were checked against the declared size (FR-SEC-09).
        mime, reason = None, "The file is larger than the size declared when the upload started"
    else:
        mime, reason = filecheck.check(f.kind, storage.read_range(f.s3_key, filecheck.HEAD_BYTES))
    if reason:
        f.upload_status, f.rejection_reason = "rejected", reason
        storage.delete(f.s3_key)
    else:
        f.upload_status, f.mime_type = "uploaded", mime or f.mime_type
    audit.record(
        db,
        user.id,
        "file.uploaded",
        case_id=case_id,
        target_type="case_file",
        target_id=str(f.id),
        ip=client_ip(request),
        details={"kind": f.kind, "status": f.upload_status, "size": size},
    )
    db.flush()
    return {
        "file_id": str(f.id),
        "status": f.upload_status,
        "rejection_reason": f.rejection_reason,
        "size_bytes": size,
    }


@router.delete("/cases/{case_id}/uploads/{file_id}", status_code=204)
def abort_upload(
    case_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> None:
    _owned_draft(db, user, case_id, request)
    f = db.get(CaseFile, file_id)
    if f is None or f.case_id != case_id:
        raise not_found("Upload")
    if f.s3_upload_id:
        storage.abort_multipart(f.s3_key, f.s3_upload_id)
    elif f.upload_status in {"uploaded", "rejected"}:
        storage.delete(f.s3_key)
    f.upload_status, f.rejection_reason, f.s3_upload_id = "rejected", "Removed by submitter", None


# --------------------------------------------------------------------------- lifecycle


@router.post("/cases/{case_id}/submit", response_model=CaseOut)
def submit_case(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> CaseOut:
    case, rel = load_case_for(
        db, user, case_id, allowed=OWNERS, ip=client_ip(request), action="case.submit", for_update=True
    )
    files = db.scalars(select(CaseFile).where(CaseFile.case_id == case.id)).all()
    if any(f.upload_status == "uploading" for f in files):
        raise conflict("uploads_in_progress", "Wait for all uploads to finish")
    good = [f for f in files if f.upload_status == "uploaded"]
    if not good:
        raise bad_request("no_files", "Add at least one image, DICOM study or document")
    svc.transition(db, case, "submitted", user.id)
    case.target_due_at = svc.target_due(db, case, case.submitted_at or svc.now())
    if any(f.kind == "dicom_upload" for f in good):
        queue.enqueue_ingest(db, str(case.id))  # FR-DCM-01, sent after commit
    else:
        svc.queue_case(db, case, user.id)  # images/documents only: nothing to import
    return case_out(db, case, rel)


@router.post("/cases/{case_id}/cancel", response_model=CaseOut)
def cancel_case(
    case_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> CaseOut:
    """FR-SUB-07: until it is claimed."""
    case, rel = load_case_for(
        db, user, case_id, allowed=OWNERS, ip=client_ip(request), action="case.cancel", for_update=True
    )
    if case.status not in {"draft", "submitted", "ingest_failed", "queued"}:
        raise conflict("cannot_cancel", "A case can only be cancelled before our radiologists claim it")
    was_queued = case.status == "queued"
    svc.transition(db, case, "cancelled", user.id)
    if was_queued:
        from app.services import realtime, scheduler

        scheduler.delete("escalation", str(case.id))
        everyone = [r.user_id for r in svc.coverage.eligible_radiologists(db)]
        realtime.push(db, everyone, "queue.case_removed", {"case_id": str(case.id)})
    return case_out(db, case, rel)


@router.get("/cases/{case_id}/files/{file_id}/download")
def download_file(
    case_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    """FR-NTF-02, AC-06, AC-08: a fresh 15-minute link after the access check."""
    case, _ = load_case_for(db, user, case_id, ip=client_ip(request), action="file.download")
    f = db.get(CaseFile, file_id)
    if f is None or f.case_id != case.id or f.upload_status not in {"uploaded", "ingested"}:
        raise not_found("File")
    if f.kind in {"image", "dicom_upload"} and user.role not in {"radiologist", "admin"}:
        # FR-VIEW-05: case owners do not open the images; radiologists and admins do.
        raise ApiError(403, "forbidden", "Images are for our radiologists")
    audit.record(
        db,
        user.id,
        "file.downloaded",
        case_id=case.id,
        target_type="case_file",
        target_id=str(f.id),
        ip=client_ip(request),
    )
    return {"url": storage.presign_get(f.s3_key, f.file_name), "expires_in": 900}
