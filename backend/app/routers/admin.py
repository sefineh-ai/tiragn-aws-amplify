"""SRS 6.8: administration (FR-ADM, FR-VER-03, FR-AUD-03, FR-AUTH-01)."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import audit, settings_store
from app.access import load_case_for
from app.auth import client_ip, require_roles
from app.db import get_session
from app.errors import bad_request, conflict, not_found
from app.models import AuditLog, Case, Claim, License, RadiologistProfile, ReportTemplate, User
from app.schemas import AdminCreateIn, ReasonIn, ReassignIn, SettingsIn, TemplateIn, TemplateOut, UserOut
from app.services import cases as svc
from app.services import coverage, demo, licenses, metrics, notify, signin_admin, storage

router = APIRouter(prefix="/admin", tags=["admin"])
Admin = Depends(require_roles("admin"))


# --------------------------------------------------------------------------- radiologists


@router.get("/radiologists")
def list_radiologists(
    admin: User = Admin, db: Session = Depends(get_session), status: str | None = Query(None, max_length=20)
) -> list[dict]:
    """FR-ADM-01: applications with their license documents (15-minute links)."""
    stmt = select(RadiologistProfile, User).join(User, User.id == RadiologistProfile.user_id)
    out = []
    for profile, user in db.execute(stmt.order_by(RadiologistProfile.created_at)).all():
        # A renewal or extra license from an approved radiologist also needs review (FR-VER-04).
        to_review = [lic for lic in licenses.awaiting_review(db, user.id) if licenses.has_document(lic)]
        needs_review = profile.verification_status == "pending" or bool(to_review)
        if status == "pending" and not needs_review:
            continue
        if status and status != "pending" and profile.verification_status != status:
            continue
        hidden = demo.redact_for(admin, user)  # a real radiologist's documents stay private
        lics = db.scalars(
            select(License).where(License.radiologist_id == user.id).order_by(License.created_at.desc())
        )
        out.append(
            {
                "user_id": str(user.id),
                "full_name": user.full_name,
                "email": hidden["email"] if hidden else user.email,
                "status": user.status,
                "country": profile.country,
                "modalities": profile.modalities,
                "subspecialties": profile.subspecialties,
                "verification_status": profile.verification_status,
                "needs_review": needs_review,
                "rejection_reason": profile.rejection_reason,
                "licenses": [
                    {
                        "id": str(lic.id),
                        "kind": lic.kind,
                        "title": lic.title,
                        "license_number": demo.HIDDEN if hidden else lic.license_number,
                        "issuing_authority": lic.issuing_authority,
                        "country": lic.country,
                        "expires_on": lic.expires_on.isoformat() if lic.expires_on else None,
                        "verified": lic.verified_at is not None,
                        "declined": lic.declined_at is not None,
                        "document_url": storage.presign_get(lic.document_s3_key)
                        if lic.document_s3_key and not hidden and storage.head(lic.document_s3_key)
                        else None,
                    }
                    for lic in lics
                ],
            }
        )
    return out


def _release_claims(db: Session, admin: User, user_id: uuid.UUID, why: str, request: Request) -> int:
    """Send a radiologist's open cases back to the queue, so nothing waits on someone who has
    lost access (FR-ADM-03)."""
    released = 0
    for claim_row in db.scalars(
        select(Claim).where(Claim.radiologist_id == user_id, Claim.active).with_for_update()
    ).all():
        case = db.scalar(select(Case).where(Case.id == claim_row.case_id).with_for_update())
        if case is not None and case.status in {"claimed", "in_review"}:
            svc.release(db, case, admin, why, ip=client_ip(request), action="admin.claim_released")
            released += 1
    return released


def _decide(
    db: Session, admin: User, user_id: uuid.UUID, approve: bool, reason: str, request: Request
) -> dict:
    profile = db.get(RadiologistProfile, user_id)
    user = db.get(User, user_id)
    if profile is None or user is None:
        raise not_found("Radiologist")
    renewal = profile.verification_status == "approved" and licenses.valid(db, user_id) is not None
    ts = datetime.now(UTC)
    if approve:
        # FR-VER-02: approval checks a real document, and verifies that license, not only the person.
        checked = licenses.verify(db, user_id, admin.id)
        if licenses.valid(db, user_id) is None:
            raise conflict(
                "no_valid_license",
                "This radiologist has no unexpired license with an uploaded document to verify",
            )
        if not licenses.has_cv(db, user_id):
            raise conflict("cv_required", "This radiologist has not uploaded a CV yet")
        action = "radiologist.license_verified" if renewal else "radiologist.approved"
        title = (
            "Your new Tiragn documents are verified"
            if renewal
            else "Your Tiragn radiologist account is approved"
        )
        body = "Thank you. Nothing else is needed." if renewal else "You can now see the case queue."
        profile.verification_status, profile.rejection_reason = "approved", None
        profile.verified_by, profile.verified_at = admin.id, ts
        details: dict = {"reason": reason, "licenses_verified": checked}
    elif renewal:
        # A bad renewal is declined on its own; access that rests on a verified license stays.
        if not any(licenses.has_document(lic) for lic in licenses.awaiting_review(db, user_id)):
            raise conflict(
                "nothing_to_decline",
                "There is no new license to decline. Suspend the account to remove access.",
            )
        declined = licenses.decline(db, user_id, reason)
        action, title = "radiologist.license_declined", "Your new Tiragn document was not accepted"
        body = f"Reason: {reason}. Your current license still gives you access."
        details = {"reason": reason, "licenses_declined": declined}
    else:
        declined = licenses.decline(db, user_id, reason)
        released = _release_claims(db, admin, user_id, f"radiologist not approved: {reason}", request)
        profile.verification_status, profile.rejection_reason = "rejected", reason
        profile.verified_by, profile.verified_at = admin.id, ts
        action, title = "radiologist.rejected", "Your Tiragn application needs attention"
        body = f"Reason: {reason}"
        details = {"reason": reason, "licenses_declined": declined, "claims_released": released}
    audit.record(
        db,
        admin.id,
        action,
        target_type="user",
        target_id=str(user_id),
        ip=client_ip(request),
        details=details,
    )
    notify.notify(db, user, "radiologist.decision", title, body, dedupe=f"decision:{user_id}:{action}:{ts}")
    return {"user_id": str(user_id), "verification_status": profile.verification_status}


@router.post("/radiologists/{user_id}/approve")
def approve(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    admin: User = Admin,
    db: Session = Depends(get_session),
) -> dict:
    return _decide(db, admin, user_id, True, body.reason, request)


@router.post("/radiologists/{user_id}/reject")
def reject(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    admin: User = Admin,
    db: Session = Depends(get_session),
) -> dict:
    demo.guard(admin)
    return _decide(db, admin, user_id, False, body.reason, request)


# --------------------------------------------------------------------------- users


@router.get("/users", response_model=list[UserOut])
def list_users(
    admin: User = Admin,
    db: Session = Depends(get_session),
    role: str | None = Query(None, max_length=20),
    q: str | None = Query(None, max_length=100),
) -> list[UserOut]:
    stmt = select(User)
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q.lower()}%"
        if demo.is_demo(admin):  # the shared account searches names only: emails stay hidden
            stmt = stmt.where(func.lower(User.full_name).like(like))
        else:
            stmt = stmt.where(func.lower(User.full_name).like(like) | func.lower(User.email).like(like))
    users = db.scalars(stmt.order_by(User.created_at.desc()).limit(500))
    out = []
    for user in users:
        row = UserOut.model_validate(user)
        hidden = demo.redact_for(admin, user)
        out.append(row.model_copy(update=hidden) if hidden else row)
    return out


@router.post("/users", response_model=UserOut, status_code=201)
def create_admin(
    body: AdminCreateIn, request: Request, admin: User = Admin, db: Session = Depends(get_session)
) -> User:
    """FR-AUTH-01: only an administrator creates administrators. The person signs up (verified
    email) and onboards first; this promotes that account."""
    demo.guard(admin)
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None:
        raise bad_request("user_not_found", "Ask the person to sign up and complete onboarding first")
    old = user.role
    user.role, user.full_name = "admin", body.full_name
    if body.phone:
        user.phone = body.phone
    audit.record(
        db,
        admin.id,
        "admin.user_promoted",
        target_type="user",
        target_id=str(user.id),
        ip=client_ip(request),
        details={"from_role": old},
    )
    db.flush()
    return user


def _set_status(
    db: Session, admin: User, user_id: uuid.UUID, status: str, reason: str, request: Request
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise not_found("User")
    if user.id == admin.id:
        raise conflict("self_action", "You cannot change your own account status")
    user.status = status
    released = 0
    if status == "suspended":
        # A suspended radiologist's cases go back to the queue at once, so nothing waits on
        # someone who can no longer sign in (FR-ADM-03).
        released = _release_claims(db, admin, user.id, f"radiologist suspended: {reason}", request)
        # FR-SEC-04: refuse sign-in and end every session; the API already refuses the token.
        signed_out = signin_admin.ban(user.auth_user_id, reason)
    else:
        signed_out = signin_admin.unban(user.auth_user_id)
    signin_admin.forget(user.auth_user_id)
    audit.record(
        db,
        admin.id,
        f"admin.user_{status}",
        target_type="user",
        target_id=str(user.id),
        ip=client_ip(request),
        details={"reason": reason, "claims_released": released, "sign_in_updated": signed_out},
    )
    db.flush()
    return user


@router.post("/users/{user_id}/suspend", response_model=UserOut)
def suspend(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    admin: User = Admin,
    db: Session = Depends(get_session),
) -> User:
    demo.guard(admin)
    return _set_status(db, admin, user_id, "suspended", body.reason, request)


@router.post("/users/{user_id}/reactivate", response_model=UserOut)
def reactivate(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    admin: User = Admin,
    db: Session = Depends(get_session),
) -> User:
    demo.guard(admin)
    return _set_status(db, admin, user_id, "active", body.reason, request)


# --------------------------------------------------------------------------- cases


@router.post("/cases/{case_id}/reassign")
def reassign(
    case_id: uuid.UUID,
    body: ReassignIn,
    request: Request,
    admin: User = Admin,
    db: Session = Depends(get_session),
) -> dict:
    """FR-ADM-03: move the claim to another approved radiologist."""
    case, _ = load_case_for(
        db, admin, case_id, ip=client_ip(request), action="admin.reassign", for_update=True
    )
    target = db.get(User, body.radiologist_id)
    eligible = {r.user_id for r in coverage.eligible_radiologists(db)}
    if target is None or target.id not in eligible:
        raise bad_request("not_eligible", "Choose an approved radiologist with a valid license")
    # FR-CLM-05: one case at a time. Check before releasing, because releasing changes timers
    # in EventBridge that a database rollback would not undo.
    held = db.scalar(select(Claim.case_id).where(Claim.radiologist_id == target.id, Claim.active))
    if held is not None and held != case.id:
        raise conflict(
            "radiologist_busy",
            f"{target.full_name} is reading another case. Choose someone else, or wait until they finish.",
            {"case_id": str(held)},
        )
    if case.status in {"claimed", "in_review"}:
        svc.release(
            db, case, admin, f"reassigned: {body.reason}", ip=client_ip(request), action="admin.reassigned"
        )
    if case.status != "queued":
        raise conflict("invalid_status", f"A {case.status} case cannot be reassigned")
    claim = svc.claim(db, case.id, target, ip=client_ip(request))
    notify.notify(
        db,
        target,
        "case.claimed",
        f"Case {case.case_number} assigned to you",
        f"An administrator assigned this case to you. Reason: {body.reason}",
        case_id=case.id,
        dedupe=f"reassign:{claim.id}",
    )
    return {"case_id": str(case.id), "radiologist_id": str(target.id), "claim_id": str(claim.id)}


# --------------------------------------------------------------------------- metrics, audit, settings


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=30)
    if start > end or (end - start).days > 366:
        raise bad_request("bad_range", "Choose a range of at most one year")
    return start, end


@router.get("/metrics")
def get_metrics(
    admin: User = Admin,
    db: Session = Depends(get_session),
    start: date | None = None,
    end: date | None = None,
) -> dict:
    return metrics.dashboard(db, *_range(start, end))


@router.get("/coverage")
def get_coverage(admin: User = Admin, db: Session = Depends(get_session), day: date | None = None) -> dict:
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    tz = get_settings().clinical_timezone
    day = day or datetime.now(ZoneInfo(tz)).date()
    return {
        "date": day.isoformat(),
        "timezone": tz,
        "hours": coverage.coverage_by_hour(db, day, tz),
        "on_duty_now": [str(r.user_id) for r in coverage.on_duty(db)],
    }


@router.get("/audit")
def search_audit(
    admin: User = Admin,
    db: Session = Depends(get_session),
    actor_id: uuid.UUID | None = None,
    case_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=60),
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(200, ge=1, le=1000),
) -> list[dict]:
    """FR-AUD-03."""
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.actor_id)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if case_id:
        stmt = stmt.where(AuditLog.case_id == case_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditLog.created_at < date_to + timedelta(days=1))
    rows = db.execute(stmt.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [
        {
            "id": str(a.id),
            "created_at": a.created_at.isoformat(),
            "actor_id": str(a.actor_id) if a.actor_id else None,
            "actor_name": name,
            "action": a.action,
            "case_id": str(a.case_id) if a.case_id else None,
            "target_type": a.target_type,
            "target_id": a.target_id,
            # The shared administrator's password is public: no one's address is shown to it.
            "ip_address": None if demo.is_demo(admin) else a.ip_address,
            "details": a.details,
        }
        for a, name in rows
    ]


@router.get("/settings")
def get_settings_(admin: User = Admin, db: Session = Depends(get_session)) -> dict:
    return settings_store.all_settings(db)


@router.put("/settings")
def put_settings(
    body: SettingsIn, request: Request, admin: User = Admin, db: Session = Depends(get_session)
) -> dict:
    """FR-ADM-05: targets, timeouts and thresholds, validated by shape."""
    demo.guard(admin)
    for key, value in body.values.items():
        if key not in settings_store.EDITABLE:
            raise bad_request("unknown_setting", f"Unknown setting {key}")
        default = settings_store.DEFAULTS[key]
        if isinstance(default, dict) and key != "facility":
            if (
                not isinstance(value, dict)
                or set(value) - set(default)
                or not all(isinstance(v, int) and 1 <= v <= 100_000 for v in value.values())
            ):
                raise bad_request("invalid_setting", f"{key} needs whole minutes per priority")
        elif isinstance(default, bool):
            if not isinstance(value, bool):
                raise bad_request("invalid_setting", f"{key} must be true or false")
        elif isinstance(default, int):
            if not isinstance(value, int) or value < 1:
                raise bad_request("invalid_setting", f"{key} must be a positive whole number")
        elif key == "facility" and not (isinstance(value, dict) and isinstance(value.get("name"), str)):
            raise bad_request("invalid_setting", "facility needs a name")
        settings_store.put(db, key, value)
    audit.record(
        db,
        admin.id,
        "admin.settings_changed",
        target_type="settings",
        ip=client_ip(request),
        details={"keys": sorted(body.values)},
    )
    return settings_store.all_settings(db)


@router.get("/report-templates", response_model=list[TemplateOut])
def list_templates(admin: User = Admin, db: Session = Depends(get_session)) -> list[ReportTemplate]:
    return list(db.scalars(select(ReportTemplate).order_by(ReportTemplate.name)))


@router.post("/report-templates", response_model=TemplateOut, status_code=201)
def create_template(
    body: TemplateIn, admin: User = Admin, db: Session = Depends(get_session)
) -> ReportTemplate:
    demo.guard(admin)
    if db.scalar(select(ReportTemplate.id).where(ReportTemplate.name == body.name)):
        raise conflict("template_exists", "A template with this name exists")
    t = ReportTemplate(**body.model_dump())
    db.add(t)
    db.flush()
    db.refresh(t)
    audit.record(db, admin.id, "admin.template_created", target_type="report_template", target_id=str(t.id))
    return t


@router.put("/report-templates/{template_id}", response_model=TemplateOut)
def update_template(
    template_id: uuid.UUID, body: TemplateIn, admin: User = Admin, db: Session = Depends(get_session)
) -> ReportTemplate:
    demo.guard(admin)
    t = db.get(ReportTemplate, template_id)
    if t is None:
        raise not_found("Template")
    if db.scalar(
        select(ReportTemplate.id).where(ReportTemplate.name == body.name, ReportTemplate.id != t.id)
    ):
        raise conflict("template_exists", "A template with this name exists")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    db.flush()
    audit.record(db, admin.id, "admin.template_updated", target_type="report_template", target_id=str(t.id))
    return t


def _cell(value: object) -> object:
    """Spreadsheets run a cell that starts with = + - @ as a formula; quote such text."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


@router.get("/export/cases.csv")
def export_csv(
    admin: User = Admin,
    db: Session = Depends(get_session),
    start: date | None = None,
    end: date | None = None,
) -> StreamingResponse:
    """FR-ADM-06."""
    rows = metrics.export_rows(db, *_range(start, end))
    buf = io.StringIO()
    cols = [
        "case_number",
        "priority",
        "modality",
        "body_part",
        "status",
        "submitted_at",
        "queued_at",
        "first_claimed_at",
        "reported_at",
        "tat_minutes",
        "radiologist",
    ]
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for r in rows:
        w.writerow({c: _cell(r.get(c)) for c in cols})
    audit.record(db, admin.id, "admin.export", target_type="cases", details={"rows": len(rows)})
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=tiragn-cases.csv"},
    )
